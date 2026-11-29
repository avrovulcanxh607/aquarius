"use strict";

const WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"];

const SETTINGS_GROUPS = [
	["Channel", [
		["channel_name", "Channel name", "text"],
		["media_root", "Media folder", "text"],
		["epg_path", "EPG file", "text"],
	]],
	["Planning", [
		["ident_seconds", "Ident length (seconds)", "number"],
		["plan_days", "Plan ahead (days, min 3)", "number"],
	]],
	["OBS (restart play)", [
		["obs_host", "Host", "text"],
		["obs_port", "Port", "number"],
		["obs_password", "Password (empty = unchanged)", "password"],
		["source_vt", "Media source", "text"],
		["scene_media", "Media scene", "text"],
		["scene_clock", "Clock scene", "text"],
		["scene_ident", "Ident scene", "text"],
		["scene_breakfiller", "Breakfiller scene", "text"],
		["scene_teletext", "Teletext scene", "text"],
	]],
	["Web (restart web)", [
		["web_host", "Host", "text"],
		["web_port", "Port", "number"],
	]],
];

const $ = (selector) => document.querySelector(selector);

function h(tag, props = {}, ...children) {
	const node = document.createElement(tag);
	for (const [key, value] of Object.entries(props)) {
		if (key === "text") node.textContent = value;
		else if (key in node) node[key] = value;
		else node.setAttribute(key, value);
	}
	node.append(...children);
	return node;
}

let schedule = { weekdays: {}, dates: {} };
let programmes = [];
let target = "weekday:monday";
let editing = null;
let busyCount = 0;

function setStatus(message, isError = false) {
	$("#status").textContent = isError ? `Error: ${message}` : message;
}

function setBusy(delta) {
	busyCount += delta;
	$("#busy").textContent = busyCount ? "Working..." : "";
	for (const button of document.querySelectorAll("[data-save]")) button.disabled = busyCount > 0;
}

async function api(method, path, body) {
	setBusy(1);
	try {
		const response = await fetch(path, {
			method,
			headers: { "Content-Type": "application/json" },
			body: body === undefined ? undefined : JSON.stringify(body),
		});
		const json = await response.json().catch(() => ({}));
		if (!response.ok) throw new Error(json.error || response.statusText);
		return json;
	} finally {
		setBusy(-1);
	}
}

// Run an action and show a failure in the status bar instead of throwing.
async function attempt(action) {
	try {
		await action();
	} catch (error) {
		setStatus(error.message, true);
	}
}

function capitalize(text) {
	return text.charAt(0).toUpperCase() + text.slice(1);
}

// ---- tabs

function showTab() {
	const name = location.hash.slice(1) || "schedule";
	for (const panel of document.querySelectorAll("[data-panel]")) panel.hidden = panel.id !== name;
	for (const tab of document.querySelectorAll("#tabs [role=tab]")) {
		tab.setAttribute("aria-selected", tab.firstElementChild.getAttribute("href") === `#${name}`);
	}
	if (name === "schedule") renderSchedule();
	if (name === "settings") attempt(loadSettings);
	if (name === "epg") attempt(loadEpg);
}

// ---- schedule

function targetSlots() {
	const [kind, key] = target.split(":");
	const holder = kind === "weekday" ? schedule.weekdays : schedule.dates;
	if (!holder[key]) holder[key] = [];
	return holder[key];
}

function slotCount(slots) {
	return `${slots.length} slot${slots.length === 1 ? "" : "s"}`;
}

function renderDayList() {
	const list = $("#day-list");
	list.replaceChildren();
	for (const day of WEEKDAYS) {
		const slots = schedule.weekdays[day] || [];
		list.append(h("option", { value: `weekday:${day}`, text: `${capitalize(day)} (${slotCount(slots)})` }));
	}
	for (const date of Object.keys(schedule.dates).sort()) {
		list.append(h("option", { value: `date:${date}`, text: `${date} (${slotCount(schedule.dates[date])})` }));
	}
	list.value = target;
	$("#remove-date").disabled = !target.startsWith("date:");
}

function renderSlots() {
	const [kind, key] = target.split(":");
	$("#day-help").textContent = kind === "weekday"
		? `Every ${capitalize(key)}, unless a date below overrides it.`
		: `Only on ${key}. This replaces the weekday schedule for that day.`;
	const body = $("#slots tbody");
	body.replaceChildren();
	const slots = targetSlots();
	if (!slots.length) body.append(h("tr", {}, h("td", { colSpan: 4, text: "No slots. Use Add slot." })));
	slots.forEach((slot, index) => body.append(slotRow(slots, slot, index)));
}

// One drop-down per programme list in a slot, plus a button to add another.
function listsCell(slot) {
	const cell = h("div", { className: "lists" });
	const draw = () => {
		cell.replaceChildren();
		slot.lists ||= [];
		slot.lists.forEach((id, i) => {
			const known = programmes.some((p) => p.id === id);
			const select = h("select", { ariaLabel: "Programme list" },
				h("option", { value: "", text: "(remove)" }),
				...(known ? [] : [h("option", { value: id, text: `${id} (missing)`, selected: true })]),
				...programmes.map((p) => h("option", { value: p.id, text: p.title, selected: p.id === id })));
			select.addEventListener("change", () => {
				if (select.value) slot.lists[i] = select.value;
				else slot.lists.splice(i, 1);
				draw();
			});
			cell.append(select);
		});
		const add = h("button", { type: "button", text: "+", title: "Add another list to rotate with" });
		add.addEventListener("click", () => {
			const free = programmes.find((p) => !slot.lists.includes(p.id));
			if (free) slot.lists.push(free.id);
			draw();
		});
		cell.append(add);
	};
	draw();
	return cell;
}

function slotRow(slots, slot, index) {
	const time = h("input", { type: "time", value: slot.start || "" });
	time.addEventListener("change", () => { slot.start = time.value; });

	const isScene = "scene" in slot;
	const type = h("select", { ariaLabel: "Slot type" },
		h("option", { value: "lists", text: "Programme", selected: !isScene }),
		h("option", { value: "scene", text: "Scene", selected: isScene }));
	type.addEventListener("change", () => {
		delete slot.lists;
		delete slot.scene;
		if (type.value === "scene") slot.scene = "";
		else slot.lists = [];
		renderSlots();
	});

	let what;
	if (isScene) {
		what = h("input", { type: "text", value: slot.scene, ariaLabel: "Scene name" });
		what.addEventListener("input", () => { slot.scene = what.value; });
	} else {
		what = listsCell(slot);
	}

	const remove = h("button", { type: "button", text: "Remove" });
	remove.addEventListener("click", () => {
		slots.splice(index, 1);
		renderSlots();
		renderDayList();
	});
	return h("tr", {}, h("td", { className: "nowrap" }, time), h("td", {}, type), h("td", {}, what), h("td", {}, remove));
}

function renderSchedule() {
	renderDayList();
	renderSlots();
}

async function loadSchedule() {
	schedule = await api("GET", "/api/schedule");
	schedule.weekdays ||= {};
	schedule.dates ||= {};
	renderSchedule();
}

async function saveSchedule() {
	for (const slots of [...Object.values(schedule.weekdays), ...Object.values(schedule.dates)]) {
		slots.sort((a, b) => (a.start || "").localeCompare(b.start || ""));
	}
	schedule = await api("PUT", "/api/schedule", schedule);
	schedule.weekdays ||= {};
	schedule.dates ||= {};
	renderSchedule();
	setStatus("Schedule saved and planning updated.");
}

$("#day-list").addEventListener("change", (event) => {
	target = event.target.value;
	renderSchedule();
});

$("#add-slot").addEventListener("click", () => {
	targetSlots().push({ start: "", lists: [] });
	renderSlots();
	renderDayList();
});

$("#add-date").addEventListener("click", () => {
	const date = $("#new-date").value;
	if (!date) return setStatus("Pick a date first.", true);
	if (!schedule.dates[date]) {
		const weekday = WEEKDAYS[(new Date(`${date}T12:00:00`).getDay() + 6) % 7];
		schedule.dates[date] = JSON.parse(JSON.stringify(schedule.weekdays[weekday] || []));
	}
	target = `date:${date}`;
	renderSchedule();
	setStatus(`Editing ${date}. Press Save schedule to keep it.`);
});

$("#remove-date").addEventListener("click", () => {
	const [kind, key] = target.split(":");
	if (kind !== "date") return;
	delete schedule.dates[key];
	target = "weekday:monday";
	renderSchedule();
});

$("#save-schedule").addEventListener("click", () => attempt(saveSchedule));

// ---- programmes

function renderProgrammeList() {
	const list = $("#programme-list");
	list.replaceChildren(...programmes.map((p) => h("option", { value: p.id, text: `${p.title} (${p.episodes})` })));
	if (editing) list.value = editing.id;
}

function renderEditor() {
	$("#programme-editor").hidden = !editing;
	if (!editing) return;
	$("#p-title").value = editing.data.title;
	$("#p-description").value = editing.data.description || "";
	const body = $("#episodes tbody");
	body.replaceChildren();
	const episodes = editing.data.episodes;
	if (!episodes.length) body.append(h("tr", {}, h("td", { colSpan: 3, text: "No episodes. Scan a folder." })));
	episodes.forEach((episode, index) => {
		const seconds = h("input", { type: "number", min: "1", step: "0.01", value: episode.duration, ariaLabel: "Duration in seconds" });
		seconds.addEventListener("change", () => { episode.duration = Number(seconds.value); });
		const remove = h("button", { type: "button", text: "Remove" });
		remove.addEventListener("click", () => {
			episodes.splice(index, 1);
			renderEditor();
		});
		body.append(h("tr", {}, h("td", { text: episode.file }), h("td", {}, seconds), h("td", {}, remove)));
	});
}

async function loadProgrammes() {
	programmes = await api("GET", "/api/programmes");
	renderProgrammeList();
}

async function openProgramme(id) {
	editing = { id, data: await api("GET", `/api/programmes/${id}`) };
	editing.data.episodes ||= [];
	renderProgrammeList();
	renderEditor();
}

async function saveProgramme() {
	editing.data.title = $("#p-title").value;
	editing.data.description = $("#p-description").value;
	editing.data = await api("PUT", `/api/programmes/${editing.id}`, editing.data);
	await loadProgrammes();
	renderEditor();
	setStatus(`Programme ${editing.id} saved and planning updated.`);
}

$("#programme-list").addEventListener("change", (event) => attempt(() => openProgramme(event.target.value)));

$("#add-programme").addEventListener("click", () => {
	const id = $("#new-programme").value.trim();
	if (!/^[a-z0-9_]+$/.test(id)) return setStatus("Use only a-z, 0-9 and _ in the id.", true);
	if (programmes.some((p) => p.id === id)) return setStatus("That id already exists.", true);
	editing = { id, data: { title: "", description: "", episodes: [] } };
	$("#new-programme").value = "";
	renderEditor();
	setStatus(`New programme ${id}. Give it a title and press Save programme.`);
});

$("#save-programme").addEventListener("click", () => attempt(saveProgramme));

$("#scan").addEventListener("click", () => attempt(async () => {
	const folder = $("#scan-folder").value.trim();
	if (!folder) throw new Error("Enter a folder inside the media root.");
	await saveProgramme();
	const before = editing.data.episodes.length;
	editing.data = await api("POST", `/api/programmes/${editing.id}/scan`, { folder });
	await loadProgrammes();
	renderEditor();
	setStatus(`Scan added ${editing.data.episodes.length - before} episode(s).`);
}));

$("#delete-programme").addEventListener("click", () => attempt(async () => {
	if (!confirm(`Delete programme ${editing.id}?`)) return;
	await api("DELETE", `/api/programmes/${editing.id}`);
	setStatus(`Programme ${editing.id} deleted.`);
	editing = null;
	await loadProgrammes();
	renderEditor();
}));

// ---- settings

function buildSettingsForm() {
	const form = $("#settings-form");
	for (const [title, fields] of SETTINGS_GROUPS) {
		const box = h("fieldset", {}, h("legend", { text: title }));
		for (const [key, label, type] of fields) {
			const input = h("input", { type, id: `s-${key}`, name: key });
			box.append(h("div", { className: "field-row" }, h("label", { htmlFor: input.id, text: label }), input));
		}
		form.append(box);
	}
	form.addEventListener("submit", (event) => event.preventDefault());
}

async function loadSettings() {
	const settings = await api("GET", "/api/settings");
	for (const [, fields] of SETTINGS_GROUPS) {
		for (const [key] of fields) $(`#s-${key}`).value = settings[key];
	}
}

$("#save-settings").addEventListener("click", () => attempt(async () => {
	const settings = {};
	for (const [, fields] of SETTINGS_GROUPS) {
		for (const [key, , type] of fields) {
			const value = $(`#s-${key}`).value;
			settings[key] = type === "number" ? Number(value) : value;
		}
	}
	await api("PUT", "/api/settings", settings);
	setStatus("Settings saved and planning updated.");
}));

// ---- EPG

async function loadEpg() {
	const items = await api("GET", "/api/epg");
	const body = $("#epg-table tbody");
	body.replaceChildren();
	if (!items.length) body.append(h("tr", {}, h("td", { colSpan: 3, text: "Nothing planned yet." })));
	let day = "";
	for (const item of items) {
		if (item.start.slice(0, 10) !== day) {
			day = item.start.slice(0, 10);
			body.append(h("tr", { className: "day" }, h("td", { colSpan: 3, text: day })));
		}
		body.append(h("tr", {},
			h("td", { className: "nowrap", text: `${item.start.slice(11, 16)} - ${item.end.slice(11, 16)}` }),
			h("td", { text: item.title }),
			h("td", { text: item.description })));
	}
	setStatus(`${items.length} programme(s) planned.`);
}

$("#refresh-epg").addEventListener("click", () => attempt(loadEpg));

// ---- start

buildSettingsForm();
window.addEventListener("hashchange", showTab);
attempt(async () => {
	await loadProgrammes();
	await loadSchedule();
	showTab();
});
