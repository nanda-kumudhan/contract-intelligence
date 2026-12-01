import { test, expect } from '@playwright/test'

test('search genuine records and inspect publication evidence', async ({ page }) => {
  await page.goto('/')
  await expect(page.getByRole('heading', { name: 'Search the published record' })).toBeVisible()
  await page.getByRole('textbox', { name: 'Search terms' }).fill('cloud')
  await page.getByRole('button', { name: 'Search', exact: true }).click()
  await expect(page.getByRole('table')).toBeVisible()
  await expect(page.getByRole('button', { name: '589-NYC-RS Offsite Back-up (NYES)', exact: true })).toBeVisible()
  await page.getByRole('table').getByRole('button').first().click()
  await expect(page.getByRole('heading', { name: 'Government sources' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Publication history' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Published changes' })).toBeVisible()
  await expect(page.locator('a[href^="https://www.find-tender.service.gov.uk/Notice/"]').first()).toBeVisible()
})

test('empty result state and keyboard access', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('textbox', { name: 'Search terms' }).fill('zzzxxyynonexistentzzxxyy')
  await page.getByRole('button', { name: 'Search', exact: true }).click()
  await expect(page.getByText('No records match these filters.', { exact: false })).toBeVisible()
  await page.keyboard.press('Control+Home')
  await page.keyboard.press('Tab')
})
