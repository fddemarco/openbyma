// jsdom has no canvas. Vega asks for a 2D context to measure text and falls back to an
// estimate when there is none; answering null up front avoids jsdom's "not implemented" error.
HTMLCanvasElement.prototype.getContext = () => null;
