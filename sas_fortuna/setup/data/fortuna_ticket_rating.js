// Fortuna Impex: star rating at the end of Helpdesk's customer ticket page
// (/helpdesk/my-tickets/<name>), once the ticket is Resolved or Closed.
// Kept in sas_fortuna/setup/data/fortuna_ticket_rating.js; every migrate copies it into the
// HD Form Script "Fortuna Ticket Rating" (customer portal). Edit the file, not the record.
//
// The server decides everything (sas_fortuna/support/ticket_rating.py): whether this person may
// rate, that the ticket is finished, that it is not rated yet; it stores the rating in
// Helpdesk's own fields (which this page's sidebar already shows) and posts it as an internal
// comment for the agent. 1-5 stars and an optional comment, final once sent.
//
// Helpdesk has no slot for this at the end of the thread, so the card is added to the page: at
// the end of the conversation (the block with data-component-id "ActivityTimeline-ticket-thread").
// In a reversed (chat-style) thread that is its first child. It is put back when Helpdesk
// re-renders the thread. If a Helpdesk update changes that block,
// the card simply does not show; the server and the sidebar keep working.
// Tests: public/js/tests/ticket_rating_form.test.js
function setupForm({ doc, call }) {
	const API = "sas_fortuna.support.ticket_rating";
	const THREAD = '[data-component-id="ActivityTimeline-ticket-thread"]';
	const COMPOSER = '[data-component-id="container-ticket-composer"]';
	const CARD_ID = "fortuna-rating-card";
	const STAR = "★";
	const ON = "#f5a623";
	const OFF = "#c0c6cc";

	// One timer per page: Helpdesk runs this script again on every change of the ticket.
	if (window.__fortunaRatingTimer) clearInterval(window.__fortunaRatingTimer);
	const old = document.getElementById(CARD_ID);
	if (old) old.remove();
	if (!doc || !doc.name) return { actions: [] };

	const ticket = doc.name;
	const page = location.pathname;
	let rating = null; // the server's answer: { can_rate, stars, comment }

	function el(tag, style, text) {
		const node = document.createElement(tag);
		if (style) node.style.cssText = style;
		if (text) node.textContent = text; // never HTML: the comment is the customer's text
		return node;
	}

	function starsRow(count, clickable, onPick) {
		const row = el("div", "display:flex;gap:4px;font-size:26px;line-height:1;margin:6px 0");
		row.setAttribute("role", clickable ? "radiogroup" : "img");
		row.setAttribute("aria-label", clickable ? "Rating" : `${count} / 5`);
		const stars = [];
		const paint = (n) => stars.forEach((s, i) => (s.style.color = i < n ? ON : OFF));
		for (let i = 1; i <= 5; i++) {
			const star = el(
				clickable ? "button" : "span",
				`background:none;border:0;padding:0 2px;color:${OFF};cursor:${clickable ? "pointer" : "default"}`,
				STAR,
			);
			if (clickable) {
				star.type = "button";
				star.setAttribute("role", "radio");
				star.setAttribute("aria-label", `${i} / 5`);
				star.addEventListener("mouseenter", () => paint(i));
				star.addEventListener("mouseleave", () => paint(row.dataset.picked || 0));
				star.addEventListener("click", () => {
					row.dataset.picked = i;
					stars.forEach((s, n) => s.setAttribute("aria-checked", String(n + 1 === i)));
					paint(i);
					onPick(i);
				});
			}
			stars.push(star);
			row.appendChild(star);
		}
		paint(count);
		return row;
	}

	function buildCard() {
		const card = el(
			"div",
			"margin:16px 16px 24px;padding:14px 16px;border:1px solid #e2e6e9;border-radius:10px;" +
				"background:#fff;color:#383838;font-size:14px",
		);
		card.id = CARD_ID;
		card.appendChild(el("div", "font-weight:600;margin-bottom:4px", "Rate this ticket"));
		if (rating.stars) {
			card.appendChild(starsRow(rating.stars, false));
			if (rating.comment) card.appendChild(el("div", "white-space:pre-wrap;margin:6px 0", rating.comment));
			card.appendChild(el("div", "color:#7c7c7c;font-size:13px", "Thank you for your feedback."));
			return card;
		}
		card.appendChild(el("div", "color:#525252", "How did we do? Your rating helps us improve."));
		let picked = 0;
		const send = el(
			"button",
			"margin-top:8px;padding:6px 14px;border-radius:8px;border:0;background:#171717;color:#fff;" +
				"cursor:pointer;opacity:.5",
			"Submit rating",
		);
		send.type = "button";
		send.disabled = true;
		card.appendChild(
			starsRow(0, true, (n) => {
				picked = n;
				send.disabled = false;
				send.style.opacity = "1";
			}),
		);
		const comment = el(
			"textarea",
			"width:100%;min-height:70px;margin-top:6px;padding:8px;border:1px solid #e2e6e9;border-radius:8px;" +
				"font:inherit;box-sizing:border-box",
		);
		comment.maxLength = 2000;
		comment.placeholder = "Anything you would like to add? (optional)";
		card.appendChild(comment);
		card.appendChild(send);
		const error = el("div", "color:#e03131;font-size:13px;margin-top:6px");
		card.appendChild(error);
		send.addEventListener("click", async () => {
			if (!picked) return;
			send.disabled = true;
			error.textContent = "";
			try {
				await call(`${API}.submit_rating`, { ticket, stars: picked, comment: comment.value });
				window.location.reload(); // the sidebar and the thread show the rating too
			} catch (e) {
				send.disabled = false;
				error.textContent = "Could not save your rating. Please try again.";
			}
		});
		return card;
	}

	// The scrolling part of the conversation, else the thread block itself.
	function threadEnd() {
		const thread = document.querySelector(THREAD);
		if (!thread) return null;
		for (const node of [thread, ...thread.querySelectorAll("*")]) {
			const overflow = getComputedStyle(node).overflowY;
			if (overflow === "auto" || overflow === "scroll") return node;
		}
		return thread;
	}

	function place() {
		if (location.pathname !== page) return clearInterval(window.__fortunaRatingTimer);
		if (!rating || !(rating.stars || rating.can_rate)) return;
		const end = threadEnd();
		if (!end) return;
		let card = document.getElementById(CARD_ID);
		if (!card) card = buildCard();
		// Clear the reply box Helpdesk floats over the bottom of the thread (shown while open).
		const composer = document.querySelector(COMPOSER);
		const below = (composer && composer.offsetHeight) || 0;
		const margin = `${below + 24}px`;
		if (card.style.marginBottom !== margin) card.style.marginBottom = margin;
		// Helpdesk 16.2's thread is a reversed column (newest at the bottom, scrolled from the
		// bottom): there the visual end is the first child.
		const reversed = (getComputedStyle(end).flexDirection || "").endsWith("reverse");
		if (reversed) {
			if (end.firstElementChild !== card) end.insertBefore(card, end.firstChild);
		} else if (end.lastElementChild !== card) {
			end.appendChild(card);
		}
	}

	call(`${API}.rating_state`, { ticket })
		.then((answer) => {
			rating = answer && answer.message !== undefined ? answer.message : answer;
			place();
			window.__fortunaRatingTimer = setInterval(() => {
				try {
					place();
				} catch (e) {
					clearInterval(window.__fortunaRatingTimer);
				}
			}, 500);
		})
		.catch(() => {}); // not this person's to rate (an agent, say): nothing to show

	return { actions: [] };
}
