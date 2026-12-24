import { Alert } from 'react-native';

export function notify(title: string, message: string): void {
  Alert.alert(title, message);
}

export function confirm(title: string, message: string, action: string, onYes: () => void): void {
  Alert.alert(title, message, [
    { text: 'Cancel', style: 'cancel' },
    { text: action, style: 'destructive', onPress: onYes },
  ]);
}
