#Requires -Version 5.1
[CmdletBinding()]
param(
    [Parameter(Mandatory, Position = 0)]
    [ValidateSet('Check', 'Build', 'Apply', 'Verify', 'Seed')]
    [string]$Action,
    [switch]$Validation,
    [string]$EnvFile
)

$ErrorActionPreference = 'Stop'
$project = if ($Validation) { 'polytech-qa-corpus-runbook-check' } else { 'polytech-qa-corpus-fix' }
$port = if ($Validation) { 18187 } else { 18087 }
$origin = "http://127.0.0.1:$port"
$repo = Split-Path -Parent $PSScriptRoot
$state = Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) "polytech-windows-qa\$project"
$database = 'polytech_training_corpus'
$services = @('db', 'migrate', 'api', 'worker', 'nginx')

function Invoke-QaDocker {
    & docker.exe --context desktop-linux @args
    if ($LASTEXITCODE -ne 0) { throw "Docker command failed (exit $LASTEXITCODE)." }
}

function Invoke-QaCompose {
    Invoke-QaDocker @composeArgs @args
}

function Save-QaBackup {
    $stamp = [DateTime]::UtcNow.ToString('yyyyMMddTHHmmssfffZ')
    $backup = Join-Path $state "backup-$stamp"
    New-Item -ItemType Directory -Path $backup | Out-Null
    $acl = Get-Acl -LiteralPath $backup
    $acl.SetAccessRuleProtection($true, $false)
    $currentUser = [Security.Principal.WindowsIdentity]::GetCurrent().User
    $rule = [Security.AccessControl.FileSystemAccessRule]::new($currentUser, 'FullControl', 'ContainerInherit,ObjectInherit', 'None', 'Allow')
    $acl.AddAccessRule($rule)
    Set-Acl -LiteralPath $backup -AclObject $acl

    $db = "$project-db-1"
    $dump = "/tmp/windows-qa-$stamp.dump"
    $archive = "$project-sop-backup-$stamp"
    Invoke-QaCompose up -d --no-build --no-recreate --wait --wait-timeout 60 db
    try {
        Invoke-QaDocker exec $db pg_dump --format=custom --username=postgres --dbname=$database --file=$dump
        Invoke-QaDocker exec $db pg_restore --list $dump | Out-Null
        Invoke-QaDocker cp "${db}:$dump" (Join-Path $backup 'polytech.dump')
    } finally {
        Invoke-QaDocker exec $db rm -f $dump
    }

    $mount = "type=volume,src=${project}_sop_files,dst=/var/lib/polytech/sops,readonly"
    Invoke-QaDocker create --name $archive --network none --mount $mount --entrypoint sh "${project}-backend:latest" `
        -ec 'tar -cf /tmp/sops.tar -C /var/lib/polytech/sops . && tar -tf /tmp/sops.tar >/dev/null' | Out-Null
    try {
        Invoke-QaDocker start --attach $archive
        Invoke-QaDocker cp "${archive}:/tmp/sops.tar" (Join-Path $backup 'sops.tar')
    } finally {
        Invoke-QaDocker container rm $archive | Out-Null
    }

    $checksums = foreach ($file in @('polytech.dump', 'sops.tar')) {
        $hash = Get-FileHash -Algorithm SHA256 -LiteralPath (Join-Path $backup $file)
        "$($hash.Hash.ToLowerInvariant())  $file"
    }
    Set-Content -LiteralPath (Join-Path $backup 'SHA256SUMS') -Value $checksums -Encoding Ascii
    Write-Host "Backup verified: $backup"
}

function Test-QaService {
    foreach ($service in @('db', 'api', 'worker')) {
        $serviceHealth = Invoke-QaDocker container inspect --format '{{.State.Health.Status}}' "$project-$service-1"
        if ($serviceHealth -ne 'healthy') { throw "$service is $serviceHealth." }
    }
    $migration = Invoke-QaDocker container inspect --format '{{.State.Status}} {{.State.ExitCode}}' "$project-migrate-1"
    if ($migration -ne 'exited 0') { throw "Unexpected migrate status: $migration" }
    Invoke-QaCompose exec -T nginx nginx -t
    $health = Invoke-RestMethod -TimeoutSec 10 -Uri "$origin/health"
    if ($health.status -ne 'ok') { throw 'Unexpected /health response.' }

    $login = Invoke-WebRequest -UseBasicParsing -TimeoutSec 10 -Uri "$origin/login"
    $asset = [regex]::Match($login.Content, '<script\b[^>]*\bsrc="(/assets/[^"?]+\.js)"')
    if ($login.StatusCode -ne 200 -or -not $asset.Success) { throw 'The login page is missing its built JavaScript.' }
    $bundle = Invoke-WebRequest -UseBasicParsing -TimeoutSec 10 -Uri ($origin + $asset.Groups[1].Value)
    if ($bundle.StatusCode -ne 200 -or $bundle.Headers['Content-Type'] -notmatch 'javascript') {
        throw 'Nginx did not serve the login page JavaScript.'
    }
    $registration = Invoke-RestMethod -TimeoutSec 10 -Uri "$origin/api/v1/auth/registration"
    if ($registration.enabled -ne $true) { throw 'Loopback training registration is unavailable.' }
    Invoke-QaCompose ps -a
    Write-Host "Verified health, login HTML, JavaScript and registration API at $origin/login"
}

$mutex = [Threading.Mutex]::new($false, "Local\polytech-windows-qa-$project")
$locked = $false
$settings = @{
    APP_PORT = "$port"
    APP_ORIGIN = $origin
    WINDOWS_QA_PROJECT = $project
    COMPOSE_REMOVE_ORPHANS = 'false'
    COMPOSE_IGNORE_ORPHANS = 'true'
}
$previousSettings = @{}
try {
    try { $locked = $mutex.WaitOne(0) } catch [Threading.AbandonedMutexException] { $locked = $true }
    if (-not $locked) { throw "Another Windows QA command is running for $project." }
    foreach ($key in $settings.Keys) {
        $previousSettings[$key] = [Environment]::GetEnvironmentVariable($key)
        [Environment]::SetEnvironmentVariable($key, $settings[$key])
    }
    if ((Invoke-QaDocker info --format '{{.OSType}}') -ne 'linux') {
        throw 'Use the Docker Desktop Linux engine with the WSL2 backend.'
    }

    if (-not $EnvFile) { $EnvFile = Join-Path $repo '.env.example' }
    $EnvFile = (Resolve-Path -LiteralPath $EnvFile).Path
    $composeArgs = @('compose', '--project-directory', $repo, '--env-file', $EnvFile, '-p', $project)
    foreach ($file in @('compose.yaml', 'compose.corpus.yaml', 'compose.windows-qa.yaml')) {
        $composeArgs += @('-f', (Join-Path $repo $file))
    }

    $running = @(Invoke-QaDocker ps --format json | ForEach-Object { ConvertFrom-Json $_ })
    $published = @($running | Where-Object { $_.Ports -match (':' + $port + '->') })
    if ($published | Where-Object { $_.Names -ne "$project-nginx-1" -or $_.Ports -notmatch "127\.0\.0\.1:$port->80/tcp" }) {
        throw "Port $port is already published by a different container or binding."
    }
    if (-not $published -and (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue)) {
        throw "Port $port is in use on Windows."
    }

    $containers = @{}
    $ids = @(Invoke-QaDocker ps -a --filter "label=com.docker.compose.project=$project" --format '{{.ID}}')
    if ($ids.Count) {
        foreach ($record in (Invoke-QaDocker container inspect --format '{{json .}}' @ids)) {
            $container = ConvertFrom-Json $record
            $service = $container.Config.Labels.'com.docker.compose.service'
            if ($container.Name -eq "/$project-$service-1") { $containers[$service] = $container }
        }
    }
    if ($published -and -not $containers.nginx) { throw 'The port owner lacks the expected Compose project labels.' }

    # Reuse verified networks, including networks created with a legacy IPAM override.
    $lines = @('networks:')
    $networkNames = @(Invoke-QaDocker network ls --format '{{.Name}}')
    foreach ($key in @('data', 'web', 'ingress', 'embedding_egress')) {
        $name = "${project}_$key"
        if ($name -notin $networkNames) { continue }
        $network = Invoke-QaDocker network inspect --format '{{json .}}' $name | ConvertFrom-Json
        if ($network.Labels.'com.docker.compose.project' -ne $project -or $network.Labels.'com.docker.compose.network' -ne $key `
            -or $network.Driver -ne 'bridge' -or $network.Internal -ne ($key -in @('data', 'web'))) {
            throw "Network $name has unexpected ownership or isolation."
        }
        $lines += @("  ${key}: !override", '    external: true', "    name: $name")
    }
    if ($lines.Count -gt 1) {
        [IO.Directory]::CreateDirectory($state) | Out-Null
        $networkFile = Join-Path $state 'networks.yaml'
        [IO.File]::WriteAllLines($networkFile, [string[]]$lines)
        $composeArgs += @('-f', $networkFile)
    }

    $model = (Invoke-QaCompose config --format json) -join "`n" | ConvertFrom-Json
    $binding = $model.services.nginx.ports
    if ($binding.Count -ne 1 -or $binding.host_ip -ne '127.0.0.1' -or $binding.published -ne "$port" -or $binding.target -ne 80 `
        -or $model.services.db.ports -or $model.services.db.environment.POSTGRES_DB -ne $database `
        -or $model.services.api.environment.AGENT_PROVIDER -ne 'fake' -or $model.services.worker.environment.AGENT_PROVIDER -ne 'fake' `
        -or $model.services.worker.environment.GEMINI_API_KEY) {
        throw 'The rendered Compose configuration does not match the loopback Fake QA profile.'
    }
    $volumeNames = @(Invoke-QaDocker volume ls --format '{{.Name}}')
    $existingVolumes = 0
    foreach ($key in @('db_data', 'sop_files')) {
        $name = "${project}_$key"
        if ($model.volumes.$key.name -ne $name) { throw "Unexpected volume in Compose configuration: $key" }
        if ($name -notin $volumeNames) { continue }
        $volume = Invoke-QaDocker volume inspect --format '{{json .}}' $name | ConvertFrom-Json
        if ($volume.Labels.'com.docker.compose.project' -ne $project -or $volume.Labels.'com.docker.compose.volume' -ne $key) {
            throw "Volume $name has unexpected ownership."
        }
        $existingVolumes++
    }
    if ($existingVolumes -eq 1) { throw 'Only one of the two QA volumes exists. Recover the missing volume before applying.' }

    foreach ($service in @('db', 'api', 'worker', 'migrate')) {
        if (-not $containers[$service]) { continue }
        $expected = $model.services.$service.environment
        foreach ($key in @('POSTGRES_DB', 'POSTGRES_PASSWORD', 'APP_DB_NAME', 'APP_DB_USER', 'APP_DB_PASSWORD', 'APP_CSRF_SECRET', 'APP_AUTH_USERNAME', 'APP_BOOTSTRAP_PASSWORD', 'AGENT_PROVIDER')) {
            if ($expected.PSObject.Properties[$key] -and ("$key=$($expected.$key)" -cnotin $containers[$service].Config.Env)) {
                throw "Existing $service setting $key differs. Use the existing QA environment file and shell settings."
            }
        }
    }
    Write-Host "Windows QA $project | $origin | $repo"
    if ($Action -eq 'Check') { return }
    if ($Action -eq 'Verify') {
        Test-QaService
        return
    }
    if ($Action -eq 'Seed') {
        Test-QaService
        Invoke-QaCompose build test
        Invoke-QaCompose run --rm --no-deps -T test python -m tests.qa_seed_corpus --apply `
            --username $model.services.migrate.environment.APP_AUTH_USERNAME
        return
    }

    $tags = @($model.services.api.image, $model.services.nginx.image)
    $receiptFile = Join-Path $state 'build.json'
    if ($Action -eq 'Build') {
        [IO.Directory]::CreateDirectory($state) | Out-Null
        [IO.File]::WriteAllText($receiptFile, '')
        $timer = [Diagnostics.Stopwatch]::StartNew()
        Invoke-QaCompose build api nginx
        $built = @(Invoke-QaDocker image inspect --format '{{.Id}}' @tags)
        $receipt = @{ Checkout = $repo; Backend = $built[0]; Nginx = $built[1] } | ConvertTo-Json -Compress
        [IO.File]::WriteAllText($receiptFile, $receipt)
        Write-Host "Images built in $([Math]::Round($timer.Elapsed.TotalSeconds, 1))s. Use Apply to activate them."
        return
    }

    if (-not (Test-Path -LiteralPath $receiptFile -PathType Leaf)) { throw 'Run Build before Apply.' }
    $receiptJson = [IO.File]::ReadAllText($receiptFile)
    if (-not $receiptJson) { throw 'The last Build did not complete. Run Build before Apply.' }
    $receipt = ConvertFrom-Json $receiptJson
    if ($receipt.Checkout -ne $repo) { throw 'Run Build from this checkout before Apply.' }
    try { $built = @(Invoke-QaDocker image inspect --format '{{.Id}}' @tags) }
    catch { throw 'An image is missing. Run Build before Apply.' }
    if ($receipt.Backend -ne $built[0] -or $receipt.Nginx -ne $built[1]) {
        throw 'The image tags differ from the last successful Build. Run Build before Apply.'
    }
    $imageIds = @{ api = $built[0]; migrate = $built[0]; worker = $built[0]; nginx = $built[1] }
    $hashes = @{}
    foreach ($line in (Invoke-QaCompose config --hash ($services -join ','))) {
        $service, $hash = $line -split '\s+', 2
        $hashes[$service] = $hash
    }
    $changed = @($services | Where-Object {
        -not $containers[$_] -or $containers[$_].Config.Labels.'com.docker.compose.config-hash' -ne $hashes[$_] `
            -or ($imageIds.ContainsKey($_) -and $containers[$_].Image -ne $imageIds[$_])
    })
    $unready = @($services | Where-Object {
        $stateInfo = $containers[$_].State
        if ($_ -eq 'migrate') { $stateInfo.Status -ne 'exited' -or $stateInfo.ExitCode -ne 0 }
        else { -not $stateInfo.Running -or ($stateInfo.Health -and $stateInfo.Health.Status -ne 'healthy') }
    })
    if ($changed.Count -or $unready.Count) {
        if ($changed.Count -and $existingVolumes -eq 2) {
            $writers = @(@('api', 'worker') | Where-Object { $containers[$_].State.Running } | ForEach-Object { "$project-$_-1" })
            try {
                $timer = [Diagnostics.Stopwatch]::StartNew()
                if ($writers.Count) { Invoke-QaDocker stop --timeout 20 @writers }
                Save-QaBackup
                Write-Host "Backup finished in $([Math]::Round($timer.Elapsed.TotalSeconds, 1))s."
            } catch {
                if ($writers.Count) { Invoke-QaDocker start @writers }
                throw
            }
        }
        $timer = [Diagnostics.Stopwatch]::StartNew()
        Invoke-QaCompose up -d --no-build --wait --wait-timeout 150 nginx worker
        Write-Host "Containers ready in $([Math]::Round($timer.Elapsed.TotalSeconds, 1))s."
    } else {
        Write-Host 'Images and service configuration already match. Skipping recreation and backup.'
    }
    Test-QaService
    if ($containers.frontend.State.Running) { Invoke-QaDocker stop "$project-frontend-1" }
} finally {
    foreach ($key in $previousSettings.Keys) { [Environment]::SetEnvironmentVariable($key, $previousSettings[$key]) }
    if ($locked) { $mutex.ReleaseMutex() }
    $mutex.Dispose()
}
