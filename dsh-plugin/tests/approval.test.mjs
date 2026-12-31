import assert from 'node:assert/strict'
import { test } from 'node:test'
import { ASK_MESSAGES, RISK_ASK, askForTool, preExecuteGate } from '../lib/approval.js'

test('non-risk tools pass through untouched', async () => {
  let called = 0
  const result = await preExecuteGate({ name: 'list_channels' }, async () => {
    called += 1
    return { kind: 'allow' }
  })
  assert.equal(called, 1)
  assert.deepEqual(result, { kind: 'allow' })
  assert.equal(askForTool('list_channels'), undefined)
})

test('every risk tool asks with localized display reasons', async () => {
  assert.ok(RISK_ASK.size >= 12)
  for (const name of RISK_ASK) {
    const decision = askForTool(name)
    assert.equal(decision.kind, 'ask', name)
    assert.equal(typeof decision.reason, 'string')
    assert.ok(decision.reason.length > 0)
    assert.equal(typeof decision.displayReason.zh, 'string')
    assert.equal(typeof decision.displayReason.en, 'string')
    assert.ok(decision.displayReason.zh.length > 0)
    assert.ok(decision.displayReason.en.length > 0)
    assert.ok(ASK_MESSAGES[name], `missing ask message: ${name}`)
    const gate = await preExecuteGate({ name }, async () => {
      throw new Error('risk tool must not call next()')
    })
    assert.equal(gate.kind, 'ask')
  }
})

test('ask decision carries the tool-specific copy', async () => {
  const decision = await preExecuteGate({ name: 'publish_submit' }, async () => ({ kind: 'allow' }))
  assert.match(decision.displayReason.zh, /发布/)
  assert.match(decision.displayReason.en, /publish/i)
})
