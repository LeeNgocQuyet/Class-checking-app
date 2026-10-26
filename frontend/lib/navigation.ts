/** Every in-app navigation gives an active editor a chance to protect its draft. */
export function allowNavigation() {
  return window.dispatchEvent(
    new Event("lectureflow:before-navigate", { cancelable: true }),
  );
}

export function navigateTo(url: string) {
  if (allowNavigation()) window.location.assign(url);
}
