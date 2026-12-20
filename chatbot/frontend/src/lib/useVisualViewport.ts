import { useEffect } from 'react';

/**
 * Syncs `window.visualViewport` dimensions to CSS custom properties
 * (`--app-height`, `--vv-offset-top`) so browsers that overlay the on-screen
 * keyboard (notably iOS Safari) keep the header, conversation, and composer
 * strictly inside the visible area without UA sniffing or fixed keyboard heights.
 */
export function useVisualViewport(): void {
  useEffect(() => {
    const root = document.documentElement;
    let rafId: number | null = null;
    let prevHeight = window.visualViewport?.height ?? window.innerHeight;

    const apply = () => {
      rafId = null;
      const vv = window.visualViewport;
      const height = Math.round(vv ? vv.height : window.innerHeight);
      const offsetTop = Math.round(vv ? vv.offsetTop : 0);

      root.style.setProperty('--app-height', `${height}px`);
      root.style.setProperty('--vv-offset-top', `${offsetTop}px`);

      const shrunk = height < prevHeight - 40;
      prevHeight = height;

      window.dispatchEvent(new CustomEvent('tm:viewport-resize', { detail: { height, shrunk } }));

      if (shrunk) {
        const active = document.activeElement;
        if (
          active instanceof HTMLElement &&
          (active.tagName === 'INPUT' ||
            active.tagName === 'SELECT' ||
            (active.tagName === 'TEXTAREA' && !active.classList.contains('composer-textarea')))
        ) {
          active.scrollIntoView({ block: 'center', behavior: 'instant' });
        }
      }
    };

    const schedule = () => {
      if (rafId !== null) return;
      rafId = window.requestAnimationFrame(apply);
    };

    apply();
    window.visualViewport?.addEventListener('resize', schedule);
    window.visualViewport?.addEventListener('scroll', schedule);
    window.addEventListener('resize', schedule);

    return () => {
      if (rafId !== null) window.cancelAnimationFrame(rafId);
      window.visualViewport?.removeEventListener('resize', schedule);
      window.visualViewport?.removeEventListener('scroll', schedule);
      window.removeEventListener('resize', schedule);
      root.style.removeProperty('--app-height');
      root.style.removeProperty('--vv-offset-top');
    };
  }, []);
}
