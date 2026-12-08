import type { Locator, Page } from '@playwright/test'

export async function moveToCompanion(page: Page, pet: Locator) {
  const bounds = await pet.boundingBox()
  if (!bounds) throw new Error('The companion has no visible bounds.')
  // The companion passes pointer events through to controls underneath it.
  const offsets = [[0.5, 0.5], [0.25, 0.25], [0.75, 0.25], [0.25, 0.75], [0.75, 0.75]]
  for (const [horizontal, vertical] of offsets) {
    const point = { x: bounds.x + bounds.width * horizontal, y: bounds.y + bounds.height * vertical }
    await page.mouse.move(point.x, point.y)
    if (await pet.evaluate((button, { x, y }) => button.contains(document.elementFromPoint(x, y)), point)) return
  }
  throw new Error('No tested point on the companion can receive pointer events.')
}
