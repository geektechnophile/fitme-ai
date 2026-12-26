// Place beside the projected lid rather than at the far edge of the rail.
export function wardrobePosition({lidX,lidY,canvasRect,mainRect,panelWidth}) {
  const inset=8;
  const desiredLeft=canvasRect.left-mainRect.left+lidX+20;
  const left=Math.max(inset,Math.min(Math.max(inset,mainRect.width-panelWidth-inset),desiredLeft));
  const desiredTop=canvasRect.top-mainRect.top+lidY;
  const top=Math.min(Math.max(inset,mainRect.height-48),Math.max(inset,desiredTop));
  return {left,top,maxHeight:Math.max(0,mainRect.height-top-inset)};
}
