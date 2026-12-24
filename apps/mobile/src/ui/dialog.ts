/** Messages and questions, drawn by DialogHost in the app's own look on every device. */
export interface Dialog {
  title: string;
  message: string;
  /** A question: what the yes button says. Without it there is only OK. */
  action?: string;
  onYes?: () => void;
}

let show: ((d: Dialog) => void) | null = null;
/** Asked before the app was drawn. */
let waiting: Dialog | null = null;

export function setDialogHost(host: ((d: Dialog) => void) | null): void {
  show = host;
  if (host && waiting) {
    const d = waiting;
    waiting = null;
    host(d);
  }
}

function open(d: Dialog): void {
  if (show) show(d);
  else waiting = d;
}

export function notify(title: string, message: string): void {
  open({ title, message });
}

export function confirm(title: string, message: string, action: string, onYes: () => void): void {
  open({ title, message, action, onYes });
}
