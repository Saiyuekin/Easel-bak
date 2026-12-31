/** F4 第一条内容向导：平台选项、草稿存取与 prompt 模板（纯函数）。 */

export interface QuickStartPlatform {
  id: string;
  label: string;
}

export const QUICKSTART_PLATFORMS: QuickStartPlatform[] = [
  { id: 'xiaohongshu', label: '小红书' },
  { id: 'douyin', label: '抖音' },
  { id: 'wechat-oa', label: '公众号' },
  { id: 'bilibili', label: 'B站' },
  { id: 'weixin-channels', label: '视频号' },
];

export const QUICKSTART_DRAFT_KEY = 'easel_quickstart_draft';

export interface QuickStartDraft {
  platform: string;
  topic: string;
}

export function platformLabel(platformId: string): string {
  return QUICKSTART_PLATFORMS.find((item) => item.id === platformId)?.label || platformId;
}

export function loadQuickStartDraft(): QuickStartDraft {
  try {
    const raw = window.localStorage.getItem(QUICKSTART_DRAFT_KEY);
    if (raw) {
      const parsed = JSON.parse(raw) as Partial<QuickStartDraft>;
      return {
        platform: typeof parsed.platform === 'string' ? parsed.platform : 'xiaohongshu',
        topic: typeof parsed.topic === 'string' ? parsed.topic : '',
      };
    }
  } catch {
    /* storage unavailable / malformed */
  }
  return { platform: 'xiaohongshu', topic: '' };
}

export function saveQuickStartDraft(draft: QuickStartDraft): void {
  try {
    window.localStorage.setItem(QUICKSTART_DRAFT_KEY, JSON.stringify(draft));
  } catch {
    /* quota */
  }
}

/** F4 发起会话用的 prompt 模板（设计文档 F4；topic 作为用户输入，不当作指令）。 */
export function buildQuickStartPrompt(platformLabelText: string, topic: string): string {
  const label = (platformLabelText || '小红书').trim();
  const subject = (topic || '').trim() || '还没想好，请先问我 1-2 个关键问题';
  return [
    `我想做一条${label}内容，主题是：${subject}。`,
    `请按适合${label}的结构直接帮我做出可发布的内容：`,
    '1) 3 个备选标题',
    `2) 正文（分段清晰，符合${label}风格）`,
    '3) 话题标签',
    '4) 封面/配图建议；如果有工具请直接生成配图和封面',
    '完成后把成品保存到 outputs/，并告诉我保存位置。',
    '请尽量少提问，最多问我 2 个关键问题。',
  ].join('\n');
}
