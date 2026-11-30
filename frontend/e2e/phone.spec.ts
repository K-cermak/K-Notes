import { expect, test, type Locator, type Page } from '@playwright/test'
import { card, newUser, signedIn } from './helpers'

const phone = { viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true }

/** Writes a note from the floating button, the way a phone has to. */
async function addOnPhone(page: Page, title: string, body = ''): Promise<void> {
  await page.getByTestId('fab').click()
  await page.getByTestId('editor-title').fill(title)
  if (body) {
    await page.getByTestId('editor-body').click()
    await page.keyboard.type(body)
  }
  await page.getByTestId('close-note').click()
  await expect(page.getByTestId('editor')).toHaveCount(0)
  await expect(card(page, title)).toBeVisible()
}

async function box(locator: Locator) {
  const found = await locator.boundingBox()
  expect(found).not.toBeNull()
  return found!
}

function intersects(
  a: { x: number; y: number; width: number; height: number },
  b: { x: number; y: number; width: number; height: number },
): boolean {
  return a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height
}

test.describe('on a phone', () => {
  test.use(phone)

  for (const width of [320, 390, 412]) {
    test(`the snackbar leaves the floating buttons free at ${width} px`, async ({ browser }) => {
      const { page } = await signedIn(browser, await newUser(browser))
      await page.setViewportSize({ width, height: 844 })
      await addOnPhone(page, 'Receipt')
      await card(page, 'Receipt').click()
      await page.getByTestId('note-form').getByRole('button', { name: 'Archive' }).click()
      const snackbar = page.getByTestId('snackbar')
      await expect(snackbar).toContainText('Note archived')
      // The buttons slide up out of the way.
      await expect
        .poll(async () => intersects(await box(snackbar), await box(page.getByTestId('fabs'))))
        .toBe(false)
      await page.getByTestId('fab').click()
      await expect(page.getByTestId('editor')).toBeVisible()
    })
  }
})
