/** 成品卡的「改写/追问」追加文案（设计文档 3.5），纯函数便于单测。 */

export type FollowUpAction =
  | 'revise'
  | 'shorter'
  | 'platform'
  | 'image'
  | 'too-long'
  | 'too-stiff'
  | 'not-me'
  | 'new-direction';

export const FEEDBACK_CHIPS: { action: FollowUpAction; label: string }[] = [
  { action: 'too-long', label: '太长' },
  { action: 'too-stiff', label: '太硬' },
  { action: 'not-me', label: '不像我' },
  { action: 'new-direction', label: '换个方向' },
];

export function buildFollowUpPrompt(action: FollowUpAction, options: { platform?: string } = {}): string {
  const platform = (options.platform || '小红书').trim();
  switch (action) {
    case 'revise':
      return '请基于上一条内容，换一个角度/结构重写一版，主题和平台不变。';
    case 'shorter':
      return '把上一条改短一点，保留核心信息和开头钩子。';
    case 'platform':
      return `把上一条改写成适合「${platform}」的版本（标题、正文长度、话题都按该平台习惯）。`;
    case 'image':
      return `请为上面这条内容生成一张封面/配图，适合「${platform}」，并保存到 outputs/。`;
    case 'too-long':
      return '再短一点，去掉冗余。';
    case 'too-stiff':
      return '语气再口语、自然一点。';
    case 'not-me':
      return '更贴合我的账号画像和平时语气。';
    case 'new-direction':
      return '换一个切入点，给 2-3 个不同角度的版本。';
    default:
      return '请基于上一条内容再优化一版。';
  }
}
