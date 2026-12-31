import { useEffect, useState } from 'react';

export type Preset = 'easel' | 'mint';

// Keep this key in sync with the pre-paint script in index.html.
export const PRESET_KEY = 'easel_preset';
export const PRESET_EVENT = 'easel-preset-change';

export function readPreset(): Preset {
  try {
    // 默认薄荷绿新版工作台（小白优先）；暖纸经典外观仍可通过「外观」或旧值 easel 切回。
    return localStorage.getItem(PRESET_KEY) === 'easel' ? 'easel' : 'mint';
  } catch {
    return 'mint';
  }
}

/** 切换视觉风格：写存储、更新根节点并通知当前页面的所有订阅者。 */
export function applyPreset(preset: Preset) {
  try { localStorage.setItem(PRESET_KEY, preset); } catch { /* Still switch for this visit. */ }
  document.documentElement.dataset.preset = preset;
  window.dispatchEvent(new CustomEvent(PRESET_EVENT, { detail: preset }));
}

/** 订阅当前视觉风格（同标签页切换与跨标签页切换都生效）。 */
export function usePreset(): Preset {
  const [preset, setPreset] = useState<Preset>(readPreset);
  useEffect(() => {
    const sync = () => setPreset(readPreset());
    const onStorage = (event: StorageEvent) => {
      if (event.key === PRESET_KEY || event.key === null) sync();
    };
    window.addEventListener(PRESET_EVENT, sync);
    window.addEventListener('storage', onStorage);
    return () => {
      window.removeEventListener(PRESET_EVENT, sync);
      window.removeEventListener('storage', onStorage);
    };
  }, []);
  return preset;
}
