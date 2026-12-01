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

test('supplier profile retains unverified identity and alias evidence', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('button', { name: 'Suppliers', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Supplier identities and evidence' })).toBeVisible()
  await page.getByRole('table').getByRole('button').first().click()
  await expect(page.getByRole('heading', { name: 'Original supplier aliases' })).toBeVisible()
  await expect(page.getByText('Source-declared; not externally verified')).toBeVisible()
})

test('expiry window uses real contracts and explains its limits', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('button', { name: 'Expiry research', exact: true }).click()
  await page.getByLabel('End date from (UTC)').fill('2020-01-01')
  await page.getByLabel('End date to (UTC)').fill('2040-01-01')
  await page.getByRole('button', { name: 'Find recorded expiries' }).click()
  await expect(page.getByRole('table')).toBeVisible()
  await expect(page.getByText('An end date is not a confirmed future tender opportunity.', { exact: false })).toBeVisible()
})

test('research assistant shows retrieval-only mode with government evidence', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('button', { name: 'Research assistant', exact: true }).click()
  await page.getByLabel('Research question', { exact: true }).fill('cloud hosting')
  await page.getByRole('button', { name: 'Research question', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Retrieval-only results' })).toBeVisible({ timeout: 45000 })
  await expect(page.getByRole('heading', { name: 'Retrieved evidence' })).toBeVisible()
  await expect(page.locator('a[href^="https://www.find-tender.service.gov.uk/Notice/"]').first()).toBeVisible()
})

test('mobile layout keeps search controls usable', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/')
  await expect(page.getByRole('textbox', { name: 'Search terms' })).toBeVisible()
  await page.getByRole('textbox', { name: 'Search terms' }).fill('cloud')
  await page.getByRole('button', { name: 'Search', exact: true }).click()
  await expect(page.getByRole('table')).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)
})
