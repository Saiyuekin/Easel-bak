import { useEffect, useState } from 'react';
import { applyPreset, readPreset } from '../lib/theme';

type ThemeMode = 'light' | 'dark' | 'system';
type Preset = 'easel' | 'mint';

// Keep this key in sync with the pre-paint script in index.html.
const THEME_KEY = 'easel_theme';
const DARK_QUERY = '(prefers-color-scheme: dark)';

function readMode(): ThemeMode {
  try {
    const stored = localStorage.getItem(THEME_KEY);
    return stored === 'light' || stored === 'dark' ? stored : 'system';
  } catch {
    return 'system';
  }
}

const MODES: { id: ThemeMode; label: string }[] = [
  { id: 'light', label: '浅色' },
  { id: 'dark', label: '深色' },
  { id: 'system', label: '跟随系统' },
];

export default function ThemeControl() {
  const [mode, setMode] = useState<ThemeMode>(readMode);
  const [preset, setPreset] = useState<Preset>(readPreset);
  const [systemDark, setSystemDark] = useState(() => window.matchMedia(DARK_QUERY).matches);
  const [open, setOpen] = useState(false);
  const dark = mode === 'dark' || (mode === 'system' && systemDark);

  useEffect(() => {
    const resolved = dark ? 'dark' : 'light';
    document.documentElement.dataset.theme = resolved;
    document.documentElement.style.colorScheme = resolved;
  }, [dark]);

  useEffect(() => {
    document.documentElement.dataset.preset = preset;
  }, [preset]);

  useEffect(() => {
    const media = window.matchMedia(DARK_QUERY);
    const onSystemChange = () => setSystemDark(media.matches);
    const onStorage = (event: StorageEvent) => {
      if (event.key === THEME_KEY || event.key === null) setMode(readMode());
      if (event.key === 'easel_preset' || event.key === null) setPreset(readPreset());
    };
    onSystemChange();
    media.addEventListener('change', onSystemChange);
    window.addEventListener('storage', onStorage);
    return () => {
      media.removeEventListener('change', onSystemChange);
      window.removeEventListener('storage', onStorage);
    };
  }, []);

  const chooseMode = (next: ThemeMode) => {
    setMode(next);
    try { localStorage.setItem(THEME_KEY, next); } catch { /* Still switch for this visit. */ }
  };

  const choosePreset = (next: Preset) => {
    setPreset(next);
    applyPreset(next);
  };

  return (
    <div className="theme-control">
      <button
        type="button"
        className="tb-icon-btn"
        aria-label={dark ? '外观设置（当前深色）' : '外观设置（当前浅色）'}
        title="外观：主题风格与深浅模式"
        aria-expanded={open}
        onClick={() => setOpen(v => !v)}
      >
        <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          {dark ? (
            <>
              <circle cx="12" cy="12" r="4" />
              <path d="M12 2v2m0 16v2M2 12h2m16 0h2M4.93 4.93l1.42 1.42m11.3 11.3 1.42 1.42M4.93 19.07l1.42-1.42m11.3-11.3 1.42-1.42" />
            </>
          ) : (
            <path d="M20.9 13.1A9 9 0 0 1 10.9 3.1a9 9 0 1 0 10 10Z" />
          )}
        </svg>
      </button>
      {open && (
        <>
          <div className="theme-backdrop" onClick={() => setOpen(false)} aria-hidden="true" />
          <div className="theme-pop" role="dialog" aria-label="外观设置">
            <div className="theme-pop-title">深浅模式</div>
            <div className="theme-pop-row">
              {MODES.map((m) => (
                <button
                  key={m.id}
                  type="button"
                  className={`theme-seg${mode === m.id ? ' on' : ''}`}
                  onClick={() => chooseMode(m.id)}
                >
                  {m.label}
                </button>
              ))}
            </div>
            <div className="theme-pop-title">工作台风格</div>
            <button
              type="button"
              className={`theme-preset-card${preset === 'easel' ? ' on' : ''}`}
              onClick={() => choosePreset('easel')}
            >
              <span className="theme-swatches" aria-hidden="true">
                <i style={{ background: '#158f9a' }} />
                <i style={{ background: '#3f56a8' }} />
                <i style={{ background: '#fafafb' }} />
              </span>
              <span>
                <b>Easel 暖纸</b>
                <small>暖纸底色 + teal / indigo，保留 Easel 原风格</small>
              </span>
            </button>
            <button
              type="button"
              className={`theme-preset-card${preset === 'mint' ? ' on' : ''}`}
              onClick={() => choosePreset('mint')}
            >
              <span className="theme-swatches" aria-hidden="true">
                <i style={{ background: '#0d8e84' }} />
                <i style={{ background: '#cbd8dd' }} />
                <i style={{ background: '#f4f7f8' }} />
              </span>
              <span>
                <b>薄荷绿办公风</b>
                <small>清爽、高密度，适合专注排期与批量创作</small>
              </span>
            </button>
          </div>
        </>
      )}
    </div>
  );
}
