import { useEffect, useState } from 'react';

/** How much of the page the phone's keyboard leaves in sight; undefined without a keyboard. */
export function seenHeight(): number | undefined {
  const seen = window.visualViewport;
  // Zoomed in with two fingers it is smaller too, but that is no keyboard.
  if (!seen || seen.scale > 1.01 || window.innerHeight - seen.height < 80) return undefined;
  return Math.round(seen.height);
}

function onChange(tell: () => void): () => void {
  const seen = window.visualViewport;
  seen?.addEventListener('resize', tell);
  seen?.addEventListener('scroll', tell);
  return () => {
    seen?.removeEventListener('resize', tell);
    seen?.removeEventListener('scroll', tell);
  };
}

/**
 * iPhones lay their keyboard over the page and push the page up behind it, so the picture
 * or the text box is gone. Here the page gets as high as what is left of the screen.
 */
export function fitAboveKeyboard(): () => void {
  const root = document.getElementById('root');
  if (!root) return () => undefined;
  let last: number | undefined;
  return onChange(() => {
    const height = seenHeight();
    if (height !== undefined) window.scrollTo(0, 0);
    if (height === last) return;
    last = height;
    root.style.flex = height === undefined ? '' : 'none';
    root.style.height = height === undefined ? '' : `${height}px`;
    if (height !== undefined) {
      requestAnimationFrame(() => document.activeElement?.scrollIntoView({ block: 'nearest' }));
    }
  });
}

/** For what does not lie in the page, such as the full screen. */
export function useSeenHeight(): number | undefined {
  const [height, setHeight] = useState(seenHeight);
  useEffect(() => onChange(() => setHeight(seenHeight())), []);
  return height;
}
