import { test } from 'node:test'
import assert from 'node:assert/strict'
import { buildSession } from '../lib/trackday/analyze.ts'
import { sampleSession } from '../lib/trackday/sample.ts'
import { lapDirection } from '../lib/trackday/tracks.ts'
import { boxSmooth, channelsUsable, lapChannels } from '../lib/trackday/channels.ts'

// The sample rider corners at 1.00 to 1.10 g, brakes at up to 0.88 g and drives out at up to 0.71 g
// (see sample.ts). The derived channels must recover those limits from positions and speed alone.
for (const hz of [25, 10, 5]) {
  test(`derived channels recover the sample model limits at ${hz} Hz`, () => {
    const s = buildSession(sampleSession({ laps: 5, hz, seed: 11 }))
    const c = lapChannels(s.laps[s.best].trace)
    assert.equal(c.s.length, c.ax.length)
    const apex = s.corners.map((k) => Math.abs(c.ay[Math.round((k.apex * c.L) / 2)])).sort((a, b) => a - b)
    const med = apex[apex.length >> 1]
    assert.ok(med > 0.9 && med < 1.15, `median apex lateral ${med.toFixed(2)} g`)
    const minAx = Math.min(...c.ax)
    const maxAx = Math.max(...c.ax)
    assert.ok(minAx < -0.7 && minAx > -1.0, `peak braking ${minAx.toFixed(2)} g`)
    assert.ok(maxAx > 0.6 && maxAx < 0.85, `peak drive ${maxAx.toFixed(2)} g`)
    const lean = Math.max(...c.lean.map(Math.abs))
    assert.ok(lean > 40 && lean < 56, `max lean ${lean.toFixed(0)} degrees`)
  })
}

test('lateral g turns through one full loop, in the lap direction', () => {
  const s = buildSession(sampleSession({ laps: 4, hz: 10, seed: 3 }))
  const c = lapChannels(s.laps[s.best].trace)
  // Heading change = sum of curvature x ds = sum of ay g / v^2 x ds.
  let turn = 0
  for (let i = 1; i < c.s.length; i++) turn += ((c.ay[i] * 9.80665) / Math.max(1, c.v[i] ** 2)) * (c.s[i] - c.s[i - 1])
  const deg = (turn * 180) / Math.PI
  const dir = lapDirection(s.laps[s.best].trace)
  assert.ok(Math.abs(Math.abs(deg) - 360) < 25, `turned ${deg.toFixed(0)} degrees`)
  assert.equal(deg > 0 ? 'ccw' : 'cw', dir)
})

test('smoothing keeps a constant and the rate gate hides low rate files', () => {
  assert.deepEqual(boxSmooth([2, 2, 2, 2, 2], 2), [2, 2, 2, 2, 2])
  assert.equal(channelsUsable(1), false)
  assert.equal(channelsUsable(10), true)
})
