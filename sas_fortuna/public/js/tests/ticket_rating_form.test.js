// Helpdesk customer ticket page: the star rating card (setup/data/fortuna_ticket_rating.js).
//   node --test apps/sas_fortuna/sas_fortuna/public/js/tests/*.test.js
// A tiny stand-in DOM: elements keep children, styles and listeners; the thread block is found
// by its data-component-id, as on the real page.
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const SOURCE = fs.readFileSync(
	path.join(__dirname, "..", "..", "..", "setup", "data", "fortuna_ticket_rating.js"),
	"utf8",
);

class Node {
	constructor(tag) {
		this.tagName = tag.toUpperCase();
		this.children = [];
		this.style = {};
		this.attrs = {};
		this.dataset = {};
		this.listeners = {};
		this.textContent = "";
		this.parent = null;
	}
	appendChild(child) {
		if (child.parent) child.parent.children = child.parent.children.filter((c) => c !== child);
		child.parent = this;
		this.children.push(child);
		return child;
	}
	remove() {
		if (this.parent) this.parent.children = this.parent.children.filter((c) => c !== this);
		this.parent = null;
	}
	get lastElementChild() {
		return this.children.at(-1) || null;
	}
	get firstElementChild() {
		return this.children[0] || null;
	}
	get firstChild() {
		return this.children[0] || null;
	}
	insertBefore(child, before) {
		if (child.parent) child.parent.children = child.parent.children.filter((c) => c !== child);
		child.parent = this;
		const at = before ? this.children.indexOf(before) : -1;
		if (at < 0) this.children.push(child);
		else this.children.splice(at, 0, child);
		return child;
	}
	setAttribute(k, v) {
		this.attrs[k] = v;
	}
	addEventListener(ev, fn) {
		this.listeners[ev] = fn;
	}
	querySelectorAll() {
		const all = [];
		const walk = (n) => n.children.forEach((c) => (all.push(c), walk(c)));
		walk(this);
		return all;
	}
	find(pred) {
		return this.querySelectorAll().find(pred);
	}
}

function page({ answer, fail = false, reversed = false } = {}) {
	const thread = new Node("div");
	const scroller = thread.appendChild(new Node("div"));
	scroller.style.overflowY = "auto";
	if (reversed) scroller.style.flexDirection = "column-reverse";
	scroller.appendChild(new Node("div")); // the messages
	const body = new Node("body");
	body.appendChild(thread);
	const calls = [];
	let tick = null;
	const env = {
		document: {
			createElement: (tag) => new Node(tag),
			querySelector: (sel) => (sel.includes("ActivityTimeline-ticket-thread") ? thread : null),
			getElementById: (id) => body.find((n) => n.id === id) || null,
		},
		window: { location: { reload: () => calls.push(["reload"]) } },
		location: { pathname: "/helpdesk/my-tickets/0042" },
		getComputedStyle: (n) => ({
			overflowY: n.style.overflowY || "visible",
			flexDirection: n.style.flexDirection || "column",
		}),
		setInterval: (fn) => ((tick = fn), 1),
		clearInterval: () => {},
	};
	const call = (method, args) => {
		calls.push([method, args]);
		if (fail) return Promise.reject(new Error("denied"));
		return Promise.resolve(method.endsWith("rating_state") ? answer : { stars: args.stars });
	};
	const setupForm = new Function(...Object.keys(env), SOURCE + "\nreturn setupForm")(
		...Object.values(env),
	);
	return { setupForm, call, calls, scroller, env, tick: () => tick && tick() };
}

const flush = () => new Promise((r) => setImmediate(r));
const card = (scroller) => scroller.children.find((n) => n.id === "fortuna-rating-card");

test("a finished, unrated ticket gets the card at the end of the conversation", async () => {
	const p = page({ answer: { can_rate: true, stars: null, comment: "" } });
	const out = p.setupForm({ doc: { name: "0042" }, call: p.call });
	assert.deepEqual(out, { actions: [] });
	await flush();
	assert.equal(p.calls[0][0], "sas_fortuna.support.ticket_rating.rating_state");
	assert.equal(p.scroller.lastElementChild, card(p.scroller));
	const stars = card(p.scroller).querySelectorAll().filter((n) => n.textContent === "★");
	assert.equal(stars.length, 5);
});

test("picking stars and sending saves the rating, then reloads", async () => {
	const p = page({ answer: { can_rate: true, stars: null, comment: "" } });
	p.setupForm({ doc: { name: "0042" }, call: p.call });
	await flush();
	const box = card(p.scroller);
	const stars = box.querySelectorAll().filter((n) => n.textContent === "★");
	const send = box.find((n) => n.textContent === "Submit rating");
	assert.equal(send.disabled, true);
	stars[3].listeners.click();
	assert.equal(send.disabled, false);
	box.find((n) => n.tagName === "TEXTAREA").value = "Good job";
	await send.listeners.click();
	const saved = p.calls.find((c) => c[0].endsWith("submit_rating"));
	assert.deepEqual(saved[1], { ticket: "0042", stars: 4, comment: "Good job" });
	assert.ok(p.calls.some((c) => c[0] === "reload"));
});

test("an existing rating is shown read only, with the comment as text", async () => {
	const p = page({ answer: { can_rate: false, stars: 2, comment: "<b>slow</b>" } });
	p.setupForm({ doc: { name: "0042" }, call: p.call });
	await flush();
	const box = card(p.scroller);
	assert.ok(box.find((n) => n.textContent === "<b>slow</b>")); // text, never HTML
	assert.equal(box.find((n) => n.textContent === "Submit rating"), undefined);
});

test("nothing to rate or show: no card", async () => {
	const p = page({ answer: { can_rate: false, stars: null, comment: "" } });
	p.setupForm({ doc: { name: "0042" }, call: p.call });
	await flush();
	assert.equal(card(p.scroller), undefined);
});

test("a refused lookup shows nothing and raises nothing", async () => {
	const p = page({ fail: true });
	p.setupForm({ doc: { name: "0042" }, call: p.call });
	await flush();
	assert.equal(card(p.scroller), undefined);
});

test("put back at the end when Helpdesk re-renders the thread", async () => {
	const p = page({ answer: { can_rate: true, stars: null, comment: "" } });
	p.setupForm({ doc: { name: "0042" }, call: p.call });
	await flush();
	p.scroller.appendChild(new (card(p.scroller).constructor)("div")); // a new message arrives
	p.tick();
	assert.equal(p.scroller.lastElementChild.id, "fortuna-rating-card");
});

test("in Helpdesk's reversed (chat-style) thread the card goes first, which shows last", async () => {
	const p = page({ answer: { can_rate: true, stars: null, comment: "" }, reversed: true });
	p.setupForm({ doc: { name: "0042" }, call: p.call });
	await flush();
	assert.equal(p.scroller.firstElementChild.id, "fortuna-rating-card");
	p.tick(); // stays put
	assert.equal(p.scroller.firstElementChild.id, "fortuna-rating-card");
	assert.equal(p.scroller.children.length, 2);
});
