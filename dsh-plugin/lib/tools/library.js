/** 内容库工具：产物树、文本读取、删除（需审批）。 */
import { makeTool, textProp } from '../utils.js'
import { mediaPreviewPath } from '../media.js'

export function createLibraryTools(client) {
  const sig = (exec) => ({ signal: exec?.signal })
  return [
    makeTool({
      name: 'list_outputs',
      title: '查看内容库/产物',
      cardKind: 'read',
      description: '列出内容库（outputs/）的产物树：项目目录、文件、大小、类型与项目 meta（标题/平台/状态/标签/交付物）。可用它找到待发布媒体的相对路径。',
      parameters: { properties: {} },
      call: (_args, exec) => client.get('/api/agent/outputs', undefined, sig(exec)),
    }),
    makeTool({
      name: 'read_output',
      title: '读取产物内容',
      cardKind: 'read',
      description: '读取内容库中某个文件的文本内容；二进制/媒体文件返回 isBinary=true 与 previewPath（可通过 dsh web 同源地址预览）。',
      parameters: {
        properties: { path: textProp('相对 outputs/ 的文件路径，例如 老街探店/小红书文案.md') },
        required: ['path'],
      },
      call: async ({ path }, exec) => {
        const value = await client.get('/api/agent/output', { path }, sig(exec))
        if (value && typeof value === 'object' && value.isBinary) {
          return { ...value, previewPath: mediaPreviewPath(path) }
        }
        return value
      },
    }),
    makeTool({
      name: 'delete_output',
      title: '删除内容库文件/项目',
      cardKind: 'delete',
      description: '删除内容库里的单个文件或整个项目目录（不可恢复；系统数据目录受保护无法删除）。会请求用户审批。',
      parameters: {
        properties: { path: textProp('相对 outputs/ 的文件或目录路径') },
        required: ['path'],
      },
      call: ({ path }, exec) => client.delete('/api/agent/output', { path }, sig(exec)),
    }),
  ]
}
