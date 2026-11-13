/**
 * The first-goal box's matcher, against the real catalogue's shapes.
 * Run: npm test (node with type stripping; no test framework).
 */
import assert from "node:assert/strict";

import { editDistance, queryWords, searchRoles, type SearchableRole } from "../src/lib/roleSearch.ts";

const role = (r: Partial<SearchableRole> & { id: string; name: string }): SearchableRole => ({
  category: "software_engineering",
  summary: "",
  postings: 0,
  areas: [],
  phrases: [],
  names_in_postings: [],
  stack_names: [],
  ...r,
});

const ROLES: SearchableRole[] = [
  role({ id: "software_engineer", name: "Software Engineer (SDE)", postings: 18, phrases: ["software developer", "sde", "trainee software engineer"], areas: [{ name: "Data structures and algorithms", short: "DSA" }] }),
  role({ id: "embedded_engineer", name: "Embedded Software Engineer", postings: 4, category: "embedded", phrases: ["embedded", "firmware"], areas: [{ name: "Embedded systems", short: "Embedded" }] }),
  role({ id: "backend_engineer", name: "Backend Developer", postings: 1, phrases: ["backend developer", "api developer"], areas: [{ name: "Backend engineering", short: "Backend" }], stack_names: ["Python + FastAPI", "PostgreSQL"] }),
  role({ id: "data_analyst", name: "Data Analyst", postings: 3, category: "data_analytics", phrases: ["data analyst", "business analyst"], areas: [{ name: "Analytics and statistics", short: "Analytics" }] }),
  role({ id: "data_scientist", name: "Data Scientist", postings: 2, category: "data_science", phrases: ["data scientist"] }),
  role({ id: "support_engineer", name: "Support Engineer", postings: 3, category: "support", phrases: ["technical support", "application support"] }),
  role({ id: "security_analyst", name: "Security Analyst (SOC)", postings: 1, category: "security", phrases: ["soc analyst"] }),
  role({ id: "python_developer", name: "Python Developer", postings: 1, phrases: ["python developer"], areas: [{ name: "Backend engineering", short: "Backend" }] }),
  role({ id: "data_engineer", name: "Data Engineer", postings: 8, category: "data_engineering", phrases: ["data engineer"], names_in_postings: ["Data Analytics Engineer"] }),
  role({ id: "apm", name: "Associate Product Manager", postings: 1, category: "product", summary: "Decide what to build and why, so the team ships the right thing." }),
  role({ id: "sdet", name: "SDET / Test Automation Engineer", postings: 2, phrases: ["sdet"] }),
  role({ id: "ml_engineer", name: "Machine Learning Engineer", postings: 2, category: "ai_ml", phrases: ["ml engineer", "machine learning"] }),
  role({ id: "mlops_engineer", name: "MLOps Engineer", postings: 1, category: "ai_ml", phrases: ["mlops", "ml platform"] }),
  role({ id: "cv_engineer", name: "Computer Vision Engineer", postings: 5, category: "ai_ml", phrases: ["computer vision", "cv ml"] }),
  role({ id: "full_stack_developer", name: "Full Stack Developer", postings: 4, phrases: ["full stack", "mern"], stack_names: ["React", "Node.js + Express"] }),
];
const ids = (q: string) => searchRoles(q, ROLES).map((m) => m.role.id);

let passed = 0;
function test(name: string, fn: () => void) {
  fn();
  passed += 1;
  console.log(`PASS ${name}`);
}

test("two letters match the start of a word, most-posted first", () => {
  const got = ids("so");
  assert.equal(got[0], "software_engineer");
  assert.ok(got.includes("embedded_engineer") && got.includes("security_analyst"));
  assert.ok(!got.includes("support_engineer"), "su-pport does not start with so");
  assert.ok(!got.includes("data_analyst"));
  assert.ok(!got.includes("apm"), "a word in a description is noise beside names that match");
});

test("a role's own phrases match, not only its name", () => {
  assert.equal(ids("sde")[0], "software_engineer");
  assert.equal(ids("firmware")[0], "embedded_engineer");
  assert.equal(ids("mern")[0], "full_stack_developer");
  assert.ok(ids("python").includes("backend_engineer"), "a role whose default stack is Python");
});

test("a sentence is read for its meaningful words", () => {
  assert.deepEqual(queryWords("I want to be a backend developer working with Python in 3 months").tokens, ["backend", "developer", "python"]);
  assert.equal(ids("I want to be a backend developer working with Python")[0], "backend_engineer");
  assert.equal(ids("sde")[0], "software_engineer", "the exact abbreviation, not SDET's prefix");
  assert.equal(ids("ml")[0], "ml_engineer", "the alias “ml engineer”, not MLOps's prefix");
});

test("one typo is forgiven", () => {
  assert.equal(editDistance("devloper", "developer"), 1);
  assert.equal(ids("backend devloper")[0], "backend_engineer");
  assert.equal(ids("anlyst")[0], "data_analyst");
});

test("the name being typed beats a role that only shares a word", () => {
  assert.equal(ids("data an")[0], "data_analyst");
  assert.equal(ids("data sc")[0], "data_scientist");
});

test("found on the live catalogue (2026-11-14): the name typed outranks a near miss", () => {
  assert.equal(ids("so")[0], "software_engineer", "Software, not SOC: the name starts with it");
  assert.equal(ids("data an")[0], "data_analyst", "not Data Engineer, though it has more postings");
  assert.equal(ids("I want to be a backend developer working with Python")[0], "backend_engineer");
  assert.equal(ids("sde")[0], "software_engineer", "the exact abbreviation, not SDET's prefix");
  assert.equal(ids("ml")[0], "ml_engineer", "the alias “ml engineer”, not MLOps's prefix");
});

test("only filler or numbers matches nothing", () => {
  assert.deepEqual(ids("I want to be a"), []);
  assert.deepEqual(ids("10 hours a week"), []);
});

test("the reason is given when the name does not show it", () => {
  const firmware = searchRoles("firmware", ROLES)[0]!;
  assert.equal(firmware.why, "also called “firmware”");
  assert.equal(searchRoles("sde", ROLES)[0]!.why, null, "the name already shows SDE");
  const named = searchRoles("data analyst", ROLES)[0]!;
  assert.equal(named.why, null);
  assert.deepEqual(named.highlight, [[0, 4], [5, 12]]);
});

console.log(`\n${passed} passed`);
