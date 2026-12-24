import { useWindowDimensions } from 'react-native';

/**
 * phone: one column and the header of the system.
 * tablet: a narrow rail with the places beside one column.
 * desktop: the full sidebar, and pages with two columns.
 */
export type Layout = 'phone' | 'tablet' | 'desktop';

export function layoutFor(width: number): Layout {
  if (width >= 1080) return 'desktop';
  return width >= 720 ? 'tablet' : 'phone';
}

export function useLayout(): Layout {
  return layoutFor(useWindowDimensions().width);
}
