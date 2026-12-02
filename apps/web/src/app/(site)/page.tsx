import { currentUser } from "@/lib/auth";
import { db } from "@/lib/db";

export const dynamic = "force-dynamic";

export default async function Home() {
  const user = await currentUser();
  if (!user) return (<><h1>Home Walkthrough</h1><p>Private 3D walkthroughs. <a href="/login">Sign in</a> to open your house.</p></>);
  const now = new Date();
  const houses = await db.house.findMany({
    where: user.role === "ADMIN" ? {} : { access: { some: { userId: user.id, OR: [{ expiresAt: null }, { expiresAt: { gt: now } }] } } },
    orderBy: { name: "asc" },
  });
  return (
    <>
      <h1>Your houses</h1>
      {houses.length === 0 ? <p>No houses yet.</p> : (
        <ul>{houses.map((h) => (<li key={h.id}>{/* plain link: the viewer runs once per page load */}<a href={`/h/${h.slug}`}>{h.name}</a></li>))}</ul>
      )}
      <form action="/api/logout" method="post">
        {user.role === "ADMIN" && <a href="/admin">Admin</a>}
        <button className="quiet" type="submit">Sign out ({user.username})</button>
      </form>
    </>
  );
}
