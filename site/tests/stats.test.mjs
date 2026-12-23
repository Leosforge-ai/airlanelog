import assert from 'node:assert/strict'
import { test } from 'node:test'
import { histogram, quantile, share, sum, summary } from '../src/lib/stats.ts'
import { dec, int, pct, tonnes } from '../src/lib/format.ts'

test('quantiles interpolate and handle empty input', () => {
  assert.equal(quantile([], 0.5), null)
  assert.equal(quantile([1, 2, 3, 4], 0.5), 2.5)
  assert.equal(quantile([10], 0.95), 10)
  assert.deepEqual(summary([3, null, 1, undefined, 2, NaN]), { n: 3, p5: 1.1, p25: 1.5, median: 2, p75: 2.5, p95: 2.9 })
})

test('the histogram keeps every value: the outliers fall in the first and last bin', () => {
  const bins = histogram([-5, 0, 1, 9.99, 10, 25, null], 0, 10, 5)
  assert.equal(bins.reduce((a, b) => a + b.count, 0), 6)
  assert.deepEqual(bins.map((b) => b.count), [3, 0, 0, 0, 3])
  assert.deepEqual([bins[0].from, bins[4].to], [0, 10])
})

test('sums and shares ignore missing values and never divide by zero', () => {
  assert.equal(sum([1, null, 2.5]), 3.5)
  assert.equal(share(1, 0), null)
  assert.equal(share(1, 4), 25)
})

test('numbers are formatted in one way and missing values say so', () => {
  assert.equal(int(15542), '15,542')
  assert.equal(tonnes(243062904), '243,063 t')
  assert.equal(pct(16.404), '16.4%')
  assert.equal(dec(null), 'n/a')
})
