import { test, expect } from '@playwright/test'

// OWNER_KEY comes from the E2E environment (.env.app.local.tpl locally, the workflow in CI).
const ownerKey = process.env.OWNER_KEY ?? ''

function fullGameMoves(count: number) {
    return Array.from({ length: count }, (_, index) => ({
        type: 'play',
        x: index % 19,
        y: Math.floor(index / 19) * 2,
        color: index % 2 === 0 ? 'B' : 'W',
    }))
}

test('owner approves a shared game, and its share page says a review is on its way', async ({ page, request }) => {
    test.skip(ownerKey.length < 32, 'OWNER_KEY is not set')

    const black = `Queue ${Date.now()}`
    const created = await request.post('/api/shares', {
        data: {
            sourceKind: 'game',
            boardSize: 19,
            gameState: { setupStones: [], moves: fullGameMoves(30), currentPlayer: 'B' },
            blackPlayerName: black,
            whitePlayerName: 'Opponent',
            handicap: 0,
            sourceRecordId: `e2e-${Date.now()}`,
        },
    })
    expect(created.ok()).toBe(true)
    const { slug } = (await created.json()) as { slug: string }

    await page.goto(`/shares/${slug}`)
    await page.locator('button[aria-label="Details"]').waitFor()
    await page.locator('button[aria-label="Details"]').click()
    await page.getByRole('tab', { name: 'Review' }).click()
    await expect(page.getByText("This game hasn't been reviewed.")).toBeVisible()


    await page.goto('/admin')
    await page.getByLabel('Owner key').fill('not the key')
    await page.getByRole('button', { name: 'Unlock' }).click()
    await expect(page.getByText("That key isn't right.")).toBeVisible()

    await page.getByLabel('Owner key').fill(ownerKey)
    await page.getByRole('button', { name: 'Unlock' }).click()

    const item = page.getByRole('listitem').filter({ hasText: black })
    await expect(item).toContainText('30 moves')
    await item.getByRole('button', { name: 'Approve' }).click()
    await expect(page.getByRole('listitem').filter({ hasText: black })).toHaveCount(0)

    await page.reload()
    await expect(page.getByRole('button', { name: 'Unlock' })).toHaveCount(0)
    await expect(page.getByRole('listitem').filter({ hasText: black })).toHaveCount(0)

    // No review job runs in E2E, so the approved review waits.
    await expect(page.getByText('Recent reviews')).toBeVisible()
    await page.goto(`/shares/${slug}`)
    await page.locator('button[aria-label="Details"]').waitFor()
    await page.locator('button[aria-label="Details"]').click()
    await page.getByRole('tab', { name: 'Review' }).click()
    await expect(page.getByText('Review requested. Starting soon...', { exact: false })).toBeVisible()
})
