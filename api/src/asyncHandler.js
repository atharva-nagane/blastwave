/** Express 4 doesn't catch rejected promises from async handlers on its
 * own; wrapping routes with this forwards them to the error middleware
 * instead of hanging the request. */
export function asyncHandler(fn) {
  return (req, res, next) => {
    Promise.resolve(fn(req, res, next)).catch(next);
  };
}
