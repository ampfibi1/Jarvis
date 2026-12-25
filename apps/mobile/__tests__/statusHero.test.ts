import { heroText } from '../src/ui/StatusHero';

describe('heroText', () => {
  it('online states', () => {
    expect(heroText('online', false, false).title).toBe('Ready');
    expect(heroText('online', false, true).tone).toBe('busy');
    expect(heroText('online', true, true).title).toBe('Stopped');
  });
  it('connecting and offline', () => {
    expect(heroText('reconnecting', false, false).tone).toBe('warn');
    const off = heroText('offline', false, false);
    expect(off.tone).toBe('bad');
    expect(off.detail).toMatch(/JARVIS runs there/);
    expect(heroText('idle', false, false).tone).toBe('bad');
  });
});
