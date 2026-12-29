import { IconCheck, IconCopy, IconSave } from "./Icons.jsx";
import SizeBar from "./SizeBar.jsx";

/**
 * The bottom bar: the wardrobe, as two dropdowns and nothing else.
 *
 * No layer icons here — the bar is the list. Each dropdown carries that layer's twenty-five
 * catalogue names verbatim, in file order, so the whole body (25 innerwear + 25 outerwear =
 * 50) is one press away. Choosing a garment in one dropdown releases the other: one garment is
 * cut at a time, which is what the studio can draft.
 *
 * The right end of the bar holds the ledger: save the Seamly files (when the draft has them),
 * copy the debug bundle, and the size rule that scales the board.
 */
export default function WardrobeBar({
  layers,
  racks,
  value,
  onPick,
  onCopy,
  copyState = "idle",
  onSave,
  hasFiles = false,
  zoom,
  onZoom,
}) {
  return (
    <footer className="bar bar-bottom">
      <div className="wardrobe" role="group" aria-label="The wardrobe">
        {layers.map((layer) => {
          const rack = racks?.[layer.id] || [];
          const chosen = value?.layerId === layer.id ? value.id : "";
          return (
            <label key={layer.id} className="drop" data-rack={layer.id}>
              <select
                className="garment-select"
                value={chosen}
                data-rack={layer.id}
                aria-label={`Choose the ${layer.short} — ${rack.length} in the wardrobe`}
                title={layer.label}
                onChange={(event) => event.target.value && onPick(layer, event.target.value)}
              >
                <option value="">{`${layer.label.split(" ")[0]}…`}</option>
                {rack.map((garment) => (
                  <option key={garment.id} value={garment.id}>
                    {garment.name}
                  </option>
                ))}
              </select>
            </label>
          );
        })}
      </div>

      <div className="bar-tools">
        {hasFiles && (
          <button
            type="button"
            className="copy-seal save-seal"
            onClick={onSave}
            aria-label="Save the Seamly .val and .smis files"
            title="Save the Seamly files"
          >
            <span className="seal-icon" aria-hidden="true">
              <IconSave />
            </span>
          </button>
        )}
        <button
          type="button"
          className={`copy-seal${copyState === "done" ? " is-done" : ""}`}
          onClick={onCopy}
          aria-label={copyState === "done" ? "Debug bundle copied" : "Copy debug log"}
          title="Copy debug log"
        >
          <span className="seal-icon" aria-hidden="true">
            {copyState === "done" ? <IconCheck /> : <IconCopy />}
          </span>
        </button>
        <SizeBar value={zoom} onChange={onZoom} />
      </div>
    </footer>
  );
}
