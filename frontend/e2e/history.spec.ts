import { expect, test, type Page } from '@playwright/test'
import { addNote, adminPage, card, newUser, openNote, signedIn } from './helpers'

/**
 * Confirms a restore, checking first that the confirmation is drawn above the history dialog: the
 * dialog below turns off its pointer events, so a click would reach a hidden confirmation too.
 */
async function confirmRestore(page: Page): Promise<void> {
  const confirmation = page.getByRole('alertdialog')
  await expect(confirmation).toBeVisible()
  const [above, below] = await page.evaluate(() =>
    ['[role="alertdialog"]', '[data-testid="note-history"]'].map((selector) =>
      Number(getComputedStyle(document.querySelector(selector)!).zIndex),
    ),
  )
  expect(above).toBeGreaterThan(below)
  await confirmation.getByRole('button', { name: 'Restore' }).click()
}

test('text overwritten on another device is restored from the version history', async ({
  browser,
}) => {
  const user = await newUser(browser)
  const a = await signedIn(browser, user)
  const b = await signedIn(browser, user)
  await addNote(a.page, 'Recipe', 'Two eggs and flour')
  await expect(card(b.page, 'Recipe')).toContainText('Two eggs')

  await openNote(b.page, 'Recipe')
  await b.page.getByTestId('editor-body').click()
  await b.page.keyboard.press('ControlOrMeta+a')
  await b.page.keyboard.type('Overwritten by mistake')
  await b.page.getByTestId('close-note').click()
  await expect(card(a.page, 'Recipe')).toContainText('Overwritten by mistake')

  await openNote(a.page, 'Recipe')
  await a.page.getByTestId('editor').getByRole('button', { name: 'More' }).click()
  await a.page.getByRole('menuitem', { name: 'Version history' }).click()
  const history = a.page.getByTestId('note-history')
  await expect(history.getByTestId('history-version')).toHaveCount(1)
  await history.getByTestId('history-version').filter({ hasText: 'Two eggs and flour' }).click()
  await expect(history.getByTestId('history-content')).toHaveText('Two eggs and flour')
  await history.getByTestId('history-restore').click()
  await confirmRestore(a.page)
  await expect(a.page.getByTestId('snackbar')).toContainText('Version restored')
  await expect(history).toHaveCount(0)
  await expect(a.page.getByTestId('editor-body')).toHaveText('Two eggs and flour')

  await expect(card(b.page, 'Recipe')).toContainText('Two eggs and flour')

  // The text the restore replaced is kept as well.
  await a.page.getByTestId('editor').getByRole('button', { name: 'More' }).click()
  await a.page.getByRole('menuitem', { name: 'Version history' }).click()
  await expect(
    history.getByTestId('history-version').filter({ hasText: 'Overwritten by mistake' }),
  ).toHaveCount(1)
})

test('a closed note restores a version from its card menu', async ({ browser }) => {
  const user = await newUser(browser)
  const a = await signedIn(browser, user)
  const b = await signedIn(browser, user)
  await addNote(a.page, 'Groceries', 'Apples and pears')
  await expect(card(b.page, 'Groceries')).toContainText('Apples')
  await openNote(b.page, 'Groceries')
  await b.page.getByTestId('editor-body').click()
  await b.page.keyboard.press('ControlOrMeta+a')
  await b.page.keyboard.type('Nothing left')
  await b.page.getByTestId('close-note').click()
  await expect(card(a.page, 'Groceries')).toContainText('Nothing left')

  await card(a.page, 'Groceries').hover()
  await card(a.page, 'Groceries').getByRole('button', { name: 'More' }).click()
  await a.page.getByRole('menuitem', { name: 'Version history' }).click()
  const history = a.page.getByTestId('note-history')
  await history.getByTestId('history-version').filter({ hasText: 'Apples and pears' }).click()
  await history.getByTestId('history-restore').click()
  await confirmRestore(a.page)
  await expect(a.page.getByTestId('snackbar')).toContainText('Version restored')
  await expect(history).toHaveCount(0)
  await expect(a.page.getByTestId('editor')).toHaveCount(0)
  await expect(card(a.page, 'Groceries')).toContainText('Apples and pears')
  await expect(card(b.page, 'Groceries')).toContainText('Apples and pears')
})

test('a note that has not reached the server offers no history', async ({ browser }) => {
  const user = await newUser(browser)
  const a = await signedIn(browser, user)
  await a.context.setOffline(true)
  await addNote(a.page, 'Offline only')
  await openNote(a.page, 'Offline only')
  await a.page.getByTestId('editor').getByRole('button', { name: 'More' }).click()
  await expect(a.page.getByRole('menuitem', { name: 'Make a copy' })).toBeVisible()
  await expect(a.page.getByRole('menuitem', { name: 'Version history' })).toHaveCount(0)
})

// The setting applies to the whole instance while other tests run, so history is never turned off.
test('an admin sets how note history is kept, and keeping fewer asks first', async ({
  browser,
}) => {
  const { page } = await adminPage(browser, 'limits')
  const form = page.getByTestId('history-settings')
  const mode = form.getByLabel('Keep')
  const save = form.getByRole('button', { name: 'Save' })
  await expect(mode).toHaveValue('versions')
  await expect(form.getByLabel('Versions of each note')).toHaveValue('30')

  await mode.selectOption('days')
  await form.getByLabel('Days').fill('0')
  await save.click()
  await expect(form).toContainText('Enter a whole number from 1 to 3650.')
  await form.getByLabel('Days').fill('5')
  await save.click()
  const dialog = page.getByRole('alertdialog')
  await expect(dialog).toContainText('Versions beyond the new limit will be deleted at once.')
  await dialog.getByRole('button', { name: 'Cancel' }).click()
  await page.reload()
  await expect(mode).toHaveValue('versions')

  await mode.selectOption('unlimited')
  await save.click()
  await expect(page.getByTestId('snackbar')).toContainText('Changes saved')
  await page.reload()
  await expect(mode).toHaveValue('unlimited')

  await mode.selectOption('versions')
  await form.getByLabel('Versions of each note').fill('30')
  await save.click()
  await dialog.getByRole('button', { name: 'Save and delete' }).click()
  await expect(page.getByTestId('snackbar')).toContainText('Changes saved')
  await page.reload()
  await expect(mode).toHaveValue('versions')
})
