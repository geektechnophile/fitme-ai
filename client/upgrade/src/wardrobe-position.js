// Screen-space rail placement: stay to the right of the canvas while tracking
// the projected top of the chamber. The panel scrolls instead of moving up.
export function wardrobePosition({lidX,lidY,canvasRect,mainRect,panelWidth}) {
  const inset=8;
  const railStart=canvasRect.right-mainRect.left+inset;
  const maxLeft=Math.max(railStart,mainRect.width-panelWidth-inset);
  const desiredLeft=canvasRect.left-mainRect.left+lidX+20;
  const left=Math.min(maxLeft,Math.max(railStart,desiredLeft));
  const desiredTop=canvasRect.top-mainRect.top+lidY;
  const top=Math.min(Math.max(inset,mainRect.height-48),Math.max(inset,desiredTop));
  return {left,top,maxHeight:Math.max(0,mainRect.height-top-inset)};
}
