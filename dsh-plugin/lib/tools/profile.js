/** 账号画像工具：列表、读取六维文件、保存、删除（需审批）、画像构建。 */
import { makeTool, objectProp, textProp } from '../utils.js'

const enc = (value) => encodeURIComponent(String(value))

export function createProfileTools(client) {
  const sig = (exec) => ({ signal: exec?.signal })
  return [
    makeTool({
      name: 'list_personas',
      title: '列出账号画像',
      cardKind: 'read',
      description: '列出账号画像（每份画像包含身份定位、内容风格、目标受众、平台运营、偏好与红线、经验沉淀六维文件）。',
      parameters: { properties: {} },
      call: (_args, exec) => client.get('/api/agent/personas', undefined, sig(exec)),
    }),
    makeTool({
      name: 'get_persona',
      title: '读取画像详情',
      cardKind: 'read',
      description: '读取指定画像的汇总内容与六维文件（identity/style/audience/platforms/preferences/memory）。',
      parameters: {
        properties: { name: textProp('画像名') },
        required: ['name'],
      },
      call: ({ name }, exec) => client.get(`/api/agent/personas/${enc(name)}`, undefined, sig(exec)),
    }),
    makeTool({
      name: 'save_persona_file',
      title: '保存画像文件',
      cardKind: 'edit',
      description: '保存画像的某个 Markdown 维度文件（如 identity.md / style.md / memory.md）。',
      parameters: {
        properties: {
          name: textProp('画像名'),
          filename: textProp('文件名（.md 结尾，如 memory.md）'),
          content: textProp('文件全文内容'),
        },
        required: ['name', 'filename', 'content'],
      },
      call: ({ name, filename, content }, exec) => client.put(`/api/agent/personas/${enc(name)}/file`, { filename, content }, sig(exec)),
    }),
    makeTool({
      name: 'delete_persona',
      title: '删除账号画像',
      cardKind: 'delete',
      description: '删除整个账号画像目录（不可恢复）。会请求用户审批。',
      parameters: {
        properties: { name: textProp('画像名') },
        required: ['name'],
      },
      call: ({ name }, exec) => client.delete(`/api/agent/personas/${enc(name)}`, undefined, sig(exec)),
    }),
    makeTool({
      name: 'build_profile',
      title: '创建画像（基线 + 后台增强）',
      cardKind: 'edit',
      description: '按表单创建新画像：立即写入六维基线文件，并在后台用 AI 增强补全细节。form 可包含 platforms（数组）、direction、tone、goal、formats、avoid、links（对象）等字段。',
      parameters: {
        properties: {
          name: textProp('画像名（不能包含 / 或 \\，不能以 . 或 _ 开头）'),
          form: objectProp('画像表单字段（platforms/direction/tone/goal/formats/avoid/links 等）'),
        },
        required: ['name'],
      },
      call: ({ name, form }, exec) => client.post('/api/agent/profile/build', { name, form: form || {} }, sig(exec)),
    }),
    makeTool({
      name: 'profile_build_status',
      title: '查询画像构建状态',
      cardKind: 'read',
      description: '查询画像 AI 增强进度：running / done / failed / unknown。',
      parameters: {
        properties: { name: textProp('画像名') },
        required: ['name'],
      },
      call: ({ name }, exec) => client.get(`/api/agent/profile/build/status/${enc(name)}`, undefined, sig(exec)),
    }),
  ]
}
