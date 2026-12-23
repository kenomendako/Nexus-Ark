export function sameContext(left, right) {
  return Boolean(left && right && left.room === right.room && left.epoch === right.epoch);
}

export function belongsToRoom(value, room) {
  return Boolean(value && typeof value === 'object' && value.room_id === room);
}

export function activePayloadBelongsToRoom(value, room) {
  return belongsToRoom(value, room) && Array.isArray(value.requests) && value.requests.every(
    request => request && typeof request === 'object' && request.room_id === room,
  );
}
