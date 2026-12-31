/** 汇总所有领域工具。 */
import { createChannelTools } from './channels.js'
import { createDiscoverTools } from './discover.js'
import { createPlanningTools } from './planning.js'
import { createPublishTools } from './publish.js'
import { createLibraryTools } from './library.js'
import { createProfileTools } from './profile.js'
import { createAnalyticsTools } from './analytics.js'
import { createOpsTools } from './ops.js'

export function createTools(client, options = {}) {
  return [
    ...createChannelTools(client),
    ...createDiscoverTools(client),
    ...createPlanningTools(client),
    ...createPublishTools(client),
    ...createLibraryTools(client),
    ...createProfileTools(client),
    ...createAnalyticsTools(client),
    ...createOpsTools(client, options),
  ]
}

export {
  createChannelTools,
  createDiscoverTools,
  createPlanningTools,
  createPublishTools,
  createLibraryTools,
  createProfileTools,
  createAnalyticsTools,
  createOpsTools,
}
