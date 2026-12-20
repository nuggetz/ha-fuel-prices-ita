import { test } from "node:test";
import assert from "node:assert/strict";
import { rows, when, mapLinks, lang, t, STRINGS, formSchema, normalizeConfig, cheapest, signDigits, shortAddress }
  from "../custom_components/fuel_prices_italy/frontend/fuel-stations-card.js";

const st = (stations) => ({ attributes: { stations } });
const A = { name: "ENI SPA (Agip Eni)", brand: "Agip Eni", price: 1.789, distance_km: 0.5, latitude: 41.9, longitude: 12.48, updated: "16/12/2026 08:51:00", logo: "/fuel_prices_italy/logos/agip-eni.png" };
const B = { name: "Mario Rossi", brand: "", price: 1.809, distance_km: 2.7, latitude: 41.92, longitude: 12.5, updated: "11/12/2026 19:00:00", logo: null };

test("rows: stations as they come, cut to max", () => {
  assert.equal(rows(st([A, B])).length, 2);
  assert.equal(rows(st([A, B]), 1).length, 1);
  assert.equal(rows(st([A, B]))[1].title, "Mario Rossi"); // no brand -> station name
  assert.equal(rows(st([A, B]))[0].title, "Agip Eni");
});

test("rows: entity missing or without stations gives an empty list", () => {
  assert.deepEqual(rows(undefined), []);
  assert.deepEqual(rows({ attributes: {} }), []);
  assert.deepEqual(rows({ attributes: { stations: "x" } }), []);
});

test("when: today shows the time, other days the date", () => {
  const now = new Date(2026, 11, 16, 12, 0);
  assert.equal(when("16/12/2026 08:51:00", now, "en"), "today 08:51");
  assert.equal(when("16/12/2026 08:51:00", now, "it"), "oggi 08:51");
  assert.equal(when("11/12/2026 19:00:00", now, "en"), "11/12");
  assert.equal(when(undefined, now, "en"), "");
});

test("map links point at the station", () => {
  const L = mapLinks(A);
  assert.match(L.apple, /daddr=41\.9,12\.48/);
  assert.match(L.google, /destination=41\.9,12\.48/);
  assert.match(L.osm, /41\.9%2C12\.48/);
  assert.match(L.geo, /^geo:41\.9,12\.48\?q=41\.9,12\.48\(Agip%20Eni\)$/);
});

test("language and translations", () => {
  assert.equal(lang({ locale: { language: "it" } }), "it");
  assert.equal(lang({ language: "fr" }), "en");
  assert.deepEqual(Object.keys(STRINGS.en).sort(), Object.keys(STRINGS.it).sort());
  assert.equal(t("it", "open_with"), "Apri con");
});

test("config: entity required, empty fields dropped", () => {
  assert.throws(() => normalizeConfig({}), /entity/);
  assert.deepEqual(normalizeConfig({ entity: "sensor.x", title: "", max_rows: null }), { entity: "sensor.x", show_date: true, layout: "list" });
});

test("editor form: entity limited to this integration's sensors", () => {
  const s = formSchema("en");
  assert.deepEqual(s.map((f) => f.name), ["entity", "title", "max_rows", "show_date", "layout"]);
  assert.deepEqual(s[0].selector.entity, { domain: "sensor", integration: "fuel_prices_italy" });
  assert.equal(s[0].required, true);
});

test("layout: list by default, sign only when asked", () => {
  assert.equal(normalizeConfig({ entity: "sensor.x" }).layout, "list");
  assert.equal(normalizeConfig({ entity: "sensor.x", layout: "sign" }).layout, "sign");
  assert.equal(normalizeConfig({ entity: "sensor.x", layout: "nonsense" }).layout, "list");
});

test("cheapest: lowest price, ties included, null without prices", () => {
  assert.equal(cheapest([A, B, { ...B, price: 1.789 }]), 1.789);
  assert.equal(cheapest([{ ...A, price: null }]), null);
  assert.equal(cheapest([]), null);
});

test("signDigits: three big digits and the third decimal small", () => {
  assert.deepEqual(signDigits(1.829), { big: [1, 8, 2], small: 9 });
  assert.deepEqual(signDigits(2), { big: [2, 0, 0], small: 0 });
  assert.deepEqual(signDigits(1.7999), { big: [1, 8, 0], small: 0 });
  assert.equal(signDigits(null), null);
  assert.equal(signDigits(12.5), null);
});

test("shortAddress: no postcode or town, all-caps made readable", () => {
  assert.equal(shortAddress("VIA ROMA 12 00100, ROMA"), "Via Roma 12");
  assert.equal(shortAddress("Via Appia Nuova 101  00183, ROMA"), "Via Appia Nuova 101");
  assert.equal(shortAddress("PIAZZA DELL'UNITA' 3"), "Piazza Dell'Unita' 3");
  assert.equal(shortAddress(undefined), "");
});

test("shortAddress: MIMIT streets with appended town and province", () => {
  assert.equal(shortAddress("S.S.189 KM. 18+760, CAMMARATA (AG)"), "S.S.189 KM. 18+760");
  assert.equal(shortAddress("Statale 640 di Porto Empedocle, Km. 10, dir. AG CL - 92100, AGRIGENTO (AG)"),
    "Statale 640 di Porto Empedocle, Km. 10, dir. AG CL");
  assert.equal(shortAddress("LUNGOMARE FALCONE BORSELLINO 2, 92100 - -, AGRIGENTO (AG)"), "Lungomare Falcone Borsellino 2");
  assert.equal(shortAddress("VIA ROMA 12 00100, ROMA (RM)"), "Via Roma 12");
  assert.equal(shortAddress("73014, GALLIPOLI (LE)"), "");
  assert.equal(shortAddress("VIA DEL SERPENTE SN 92013, MENFI (AG)  92013, MENFI (AG)"), "Via Del Serpente SN");
  assert.equal(shortAddress("VIA IMERA SN 92100, AGRIGENTO (AG) 10 92100, AGRIGENTO (AG)"), "Via Imera SN");
});

test("shortAddress: preserve road abbreviations in uppercase streets", () => {
  for (const token of ["S.P.", "SS16", "SP", "KM", "SN", "SNC", "S.N.C"]) {
    assert.equal(shortAddress("VIA ROMA " + token), "Via Roma " + token);
  }
});
