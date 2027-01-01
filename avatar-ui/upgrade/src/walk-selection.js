// A fit-only job must not accidentally request or submit a walk style.
export function selectedWalk(videoEnabled, value) {
  return videoEnabled && typeof value === 'string' ? value : '';
}
