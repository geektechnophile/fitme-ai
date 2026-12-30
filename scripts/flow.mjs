/** Boots jsdom, then imports the bundled app and runs scripts/flow.jsx. */
import { JSDOM } from "jsdom";

const dom = new JSDOM('<!doctype html><html><body><div id="root"></div></body></html>', {
  url: "http://localhost:5173/",
  pretendToBeVisual: true,
});
const { window } = dom;

global.window = window;
global.document = window.document;
Object.defineProperty(global, "navigator", { configurable: true, value: window.navigator });
global.HTMLElement = window.HTMLElement;
global.Element = window.Element;
global.Node = window.Node;
global.SVGElement = window.SVGElement;
global.Event = window.Event;
global.FileReader = window.FileReader;
global.MouseEvent = window.MouseEvent;
global.KeyboardEvent = window.KeyboardEvent;
global.getComputedStyle = window.getComputedStyle.bind(window);
global.requestAnimationFrame = window.requestAnimationFrame.bind(window);
global.cancelAnimationFrame = window.cancelAnimationFrame.bind(window);
global.IS_REACT_ACT_ENVIRONMENT = true;
// framer-motion builds AbortControllers for gesture listeners; jsdom only accepts its own.
global.AbortController = window.AbortController;
global.AbortSignal = window.AbortSignal;

window.matchMedia = window.matchMedia || (() => ({ matches: false, addListener() {}, removeListener() {}, addEventListener() {}, removeEventListener() {} }));
global.ResizeObserver = class { observe() {} unobserve() {} disconnect() {} };
global.IntersectionObserver = class { observe() {} unobserve() {} disconnect() {} };
window.HTMLElement.prototype.scrollIntoView = () => {};

const { run } = await import("../.smoke/flow/flow.js");
await run();
