import { db } from "@/lib/db";
import { signupAllowed } from "@/lib/signup";

/** The page a signed-out visitor sees: what the service does for an architect and their client, what to send, and the
 *  way in. A demo button appears only when DEMO_SLUG names a house whose link is open to anyone; "Ask for an account"
 *  only when CONTACT_EMAIL is set (sign-up is closed by default, accounts are made by the admin). */
export default async function Landing() {
  const slug = (process.env.DEMO_SLUG ?? "").trim();
  const demo = slug ? await db.house.findFirst({ where: { slug, shareMode: "OPEN", activeVersion: { gt: 0 } }, select: { slug: true } }).catch(() => null) : null;
  const contact = (process.env.CONTACT_EMAIL ?? "").trim();
  const mail = /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(contact)
    ? `mailto:${contact}?subject=${encodeURIComponent("Walkthrough account")}&body=${encodeURIComponent("Hello, I would like an account to turn my floor plans into walkthroughs.")}`
    : null;
  return (
    <div className="landing">
      <p className="kicker">Home Walkthrough</p>
      <h1>Your client walks through the design on their phone</h1>
      <p className="lead">Send a floor plan: a DXF or PDF straight from CAD, a scan, or a photo of the drawing. You get a link your
        client opens on any phone and walks through in 3D, at true scale, with doors, windows, stairs, furniture and
        daylight. No app to install.</p>
      <p className="cta">
        {demo && <a className="button" href={`/h/${demo.slug}`} data-testid="demo">Walk through a demo house</a>}
        <a className={demo ? "button quiet" : "button"} href="/login">Sign in</a>
        {mail ? <a className="button quiet" href={mail}>Ask for an account</a>
          : signupAllowed() ? <a className="button quiet" href="/signup">Create an account</a> : null}
      </p>

      <h2>How it works</h2>
      <ol className="steps">
        <li><strong>Upload the plan.</strong> Auto-trace reads walls, doors, windows, room names and the scale. A DXF keeps its
          exact units; a photo is straightened first.</li>
        <li><strong>Check the draft.</strong> Fix anything in the trace editor on your phone or laptop, say what each room is
          for and pick a style. A 3D preview shows the house before it is built.</li>
        <li><strong>Share the link.</strong> Private to people you invite, open to anyone with the link, or open with a username
          and password. Change it at any time.</li>
      </ol>

      <h2>What your client gets</h2>
      <ul className="gets">
        <li>Walk room to room with one thumb, at eye height, through doorways and up the stairs to the terrace.</li>
        <li>Day and evening light, baked so it looks right on an ordinary phone.</li>
        <li>A guided tour that visits every room, and a small plan to jump to any room.</li>
        <li>Furniture they can move to try their own layout, without changing yours.</li>
      </ul>

      <h2>Checked like a site visit</h2>
      <p>Every build follows the rules you would check on site: each room can be reached from the entrance, door swings
        clear the furniture, stairs keep a rise of 100 to 190 mm, a going of at least 250 mm and 2 m of headroom, and the
        whole storey keeps one height (ceilings, door heads, wall tops). The phone download stays under 30 MB.</p>

      <h2>What to send</h2>
      <table className="send">
        <tbody>
          <tr><th>Best</th><td>DXF (AutoCAD, ArchiCAD, Revit, SketchUp exports): exact scale, cleanest walls.</td></tr>
          <tr><th>Good</th><td>PDF of the plan sheet, or a clean scan (PNG, JPEG). Room sizes or one dimension written on it set the scale.</td></tr>
          <tr><th>Works</th><td>A photo of a printed plan, taken square to the page in good light.</td></tr>
        </tbody>
      </table>
      <p className="muted">Ground floor plus a roof terrace today. Files up to 4 MB.</p>
    </div>
  );
}
