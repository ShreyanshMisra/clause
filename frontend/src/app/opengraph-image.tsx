import { ImageResponse } from "next/og";

export const alt = "Clause: spot illegal clauses in your Massachusetts lease";
export const size = { width: 1200, height: 630 };
export const contentType = "image/png";

// Social card rendered at build time (no binary asset to maintain).
export default function OpengraphImage() {
  const rows = [
    { w: 620, c: "#D9D5C7" },
    { w: 540, c: "#D9D5C7" },
    { w: 600, c: "#E5484D", label: "Illegal · M.G.L. c.186 §15B" },
    { w: 480, c: "#D9D5C7" },
    { w: 560, c: "#E8833A", label: "High · M.G.L. c.186 §15" },
    { w: 420, c: "#D9D5C7" },
  ];
  return new ImageResponse(
    (
      <div style={{ width: "100%", height: "100%", display: "flex", background: "#FAF9F5", padding: 72, fontFamily: "sans-serif" }}>
        <div style={{ display: "flex", flexDirection: "column", justifyContent: "center", width: 560 }}>
          <div style={{ display: "flex", color: "#CC785C", fontSize: 28, fontWeight: 700, letterSpacing: 6 }}>CLAUSE</div>
          <div style={{ display: "flex", flexDirection: "column", marginTop: 28, fontSize: 68, fontWeight: 700, color: "#141413", lineHeight: 1.05, letterSpacing: -2 }}>
            <span>Know what</span>
            <span>you&apos;re <span style={{ color: "#D97757", marginLeft: 16 }}>signing.</span></span>
          </div>
          <div style={{ display: "flex", marginTop: 28, fontSize: 28, color: "#3D3D3A", lineHeight: 1.4 }}>
            Flags clauses in Massachusetts leases that break tenant law, with exact highlights and grounded citations.
          </div>
        </div>
        <div style={{ display: "flex", flexDirection: "column", justifyContent: "center", marginLeft: 48, padding: 40, width: 440, background: "#F0EEE6", borderRadius: 28, gap: 22 }}>
          {rows.map((r, i) => (
            <div key={i} style={{ display: "flex", flexDirection: "column", gap: 8 }}>
              <div style={{ display: "flex", height: 16, width: r.w / 1.7, borderRadius: 8, background: r.c, opacity: r.label ? 0.75 : 1 }} />
              {r.label && <div style={{ display: "flex", fontSize: 20, color: r.c, fontWeight: 600 }}>{r.label}</div>}
            </div>
          ))}
        </div>
      </div>
    ),
    size
  );
}
