import { act, createElement } from 'react';
import { createRoot } from 'test-renderer';

import { Touchpad } from '../src/features/screen/Touchpad';

const touch = { touches: [{ pageX: 1, pageY: 1 }], changedTouches: [], pageX: 1, pageY: 1 };
const event = {
  nativeEvent: touch,
  touchHistory: {
    touchBank: [{ touchActive: true, startPageX: 1, startPageY: 1, startTimeStamp: 1, currentPageX: 1, currentPageY: 1, currentTimeStamp: 1, previousPageX: 1, previousPageY: 1, previousTimeStamp: 1 }],
    numberActiveTouches: 1,
    indexOfSingleActiveTouch: 0,
    mostRecentTimeStamp: 1,
  },
};

it.each([true, false])('lets the page scroll again when it goes away (under a finger: %s)', async (finger) => {
  const onActive = jest.fn();
  const nothing = () => undefined;
  const root = createRoot();
  await act(async () =>
    root.render(createElement(Touchpad, { onMove: nothing, onScroll: nothing, onTap: nothing, onActive })),
  );
  const pad = root.container.queryAll((i) => typeof i.props.onResponderGrant === 'function')[0]!;
  if (finger) {
    await act(async () => pad.props.onResponderGrant(event));
    expect(onActive).toHaveBeenLastCalledWith(true);
  }
  // Somebody else took control, so the pad is taken away.
  await act(async () => root.unmount());
  if (finger) expect(onActive).toHaveBeenLastCalledWith(false);
  else expect(onActive).not.toHaveBeenCalled();
});
