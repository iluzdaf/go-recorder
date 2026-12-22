import { test, expect } from '@playwright/test'

function moves(count: number) {
    return Array.from({ length: count }, (_, index) => ({
        type: 'play',
        x: index % 19,
        y: Math.floor(index / 19) * 2,
        color: index % 2 === 0 ? 'B' : 'W',
    }))
}

test('a variation shared from a game shows as a branch of that game, linked back to it', async ({ page, request }) => {
    const game = moves(12)
    const parent = await request.post('/api/shares', {
        data: {
            sourceKind: 'game',
            boardSize: 19,
            gameState: { setupStones: [], moves: game, currentPlayer: 'B' },
            blackPlayerName: 'Ann',
            whitePlayerName: 'Ben',
            handicap: 0,
        },
    })
    expect(parent.ok()).toBe(true)
    const { slug } = (await parent.json()) as { slug: string }

    const child = await request.post('/api/shares', {
        data: {
            sourceKind: 'draft',
            draftKind: 'variation',
            parentShareSlug: slug,
            baseMoveCount: 6,
            boardSize: 19,
            gameState: {
                setupStones: [],
                moves: [...game.slice(0, 6), { type: 'play', x: 10, y: 10, color: 'B' }],
                currentPlayer: 'W',
            },
            blackPlayerName: null,
            whitePlayerName: null,
            handicap: 0,
        },
    })
    expect(child.ok()).toBe(true)
    const { slug: childSlug } = (await child.json()) as { slug: string }

    await page.goto(`/shares/${slug}`)
    const tree = page.getByRole('group', { name: 'Game tree' })
    await expect(tree).toBeVisible()
    // step to move 7: the shared variation is played instead of it
    for (let i = 0; i < 5; i++) await page.getByRole('button', { name: 'Previous move' }).click()
    await page.getByRole('button', { name: 'Next variation' }).click()
    await expect(page.getByRole('button', { name: 'Next variation' })).toBeEnabled()

    await page.locator('button[aria-label="Details"]').click()
    await page.getByRole('tab', { name: 'Variations' }).click()
    // Details → Variations groups variations under a heading for their move (no longer a "From move N" row)
    await expect(page.getByRole('heading', { level: 3, name: 'Move 7', exact: true })).toBeVisible()
    await expect(page.getByRole('link', { name: 'Open', exact: true })).toHaveAttribute('href', `/shares/${childSlug}`)

    await page.getByRole('link', { name: 'Open', exact: true }).click()
    await page.waitForURL(`**/shares/${childSlug}`)
    await page.locator('button[aria-label="Details"]').click()
    await expect(page.getByRole('tab', { name: 'Review' })).toHaveCount(0)
    await page.getByRole('tab', { name: 'Share' }).click()
    await page.getByRole('button', { name: 'Go to the original game' }).click()
    await page.waitForURL(`**/shares/${slug}`)
})
