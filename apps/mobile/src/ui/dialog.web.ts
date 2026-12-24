/** React Native's Alert does nothing in a browser. */
export function notify(title: string, message: string): void {
  window.alert(`${title}\n\n${message}`);
}

export function confirm(title: string, message: string, _action: string, onYes: () => void): void {
  if (window.confirm(`${title}\n\n${message}`)) onYes();
}
