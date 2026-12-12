import path from "node:path";

import { expect, test, type Page } from "@playwright/test";

const CV = path.resolve(__dirname, "../../backend/tests/fixtures/cvs/alex_example_ml_engineer.pdf");

async function uploadAndSetup(page: Page, mode: "voice" | "text") {
  await page.goto("/");
  await expect(page.getByText("Your interviewer is an AI")).toBeVisible();
  await page.getByRole("link", { name: "Start a mock interview" }).click();
  await page.getByTestId("cv-input").setInputFiles(CV);
  await expect(page.getByTestId("profile-summary")).toContainText("Machine Learning Engineer");
  await expect(page.getByLabel("Interview mode")).toHaveValue("voice");
  await page.getByLabel("Interview mode").selectOption(mode);
  await page.getByRole("button", { name: "Start" }).click();
}

test("voice mode: live conversation with avatar, typed fallback, report", async ({ page }) => {
  await uploadAndSetup(page, "voice");
  await expect(page.getByTestId("avatar")).toBeVisible();
  await page.getByRole("button", { name: "Join interview" }).click();

  const transcript = page.getByTestId("transcript");
  await expect(transcript.locator("li").first()).toContainText("Question 1");

  // The fake microphone streams a tone; the fake Live provider hears it as an answer.
  await expect(transcript).toContainText("five years of experience", { timeout: 15_000 });
  await page.getByRole("button", { name: "Mute microphone" }).click();
  await expect(page.getByRole("button", { name: "Unmute microphone" })).toBeVisible();

  const count = await transcript.locator("li").count();
  await page.getByLabel("Type an answer").fill("A typed answer about MLflow pipelines.");
  await page.getByRole("button", { name: "Send" }).click();
  await expect(transcript).toContainText("A typed answer about MLflow pipelines.");
  await expect(transcript.locator("li")).toHaveCount(count + 2);

  await page.getByRole("button", { name: "End interview" }).click();
  await page.getByRole("button", { name: "Confirm: end now" }).click();
  await page.getByRole("link", { name: "See my feedback" }).click();
  const report = page.getByTestId("report");
  await expect(report).toContainText("Your screening feedback");
  await expect(report).toContainText("five years of experience");
});

test("text mode: interview by voice clip and text, get report, delete data", async ({ page }) => {
  await uploadAndSetup(page, "text");

  const transcript = page.getByTestId("transcript");
  await expect(transcript.locator("li").first()).toContainText("Question 1");

  // Voice answer: fake microphone, fake STT returns a fixed transcript.
  await page.getByRole("button", { name: "Answer by voice" }).click();
  await page.waitForTimeout(800);
  await page.getByRole("button", { name: "Stop recording" }).click();
  const answer = page.getByLabel("Your answer");
  await expect(answer).toHaveValue(/five years of experience/);
  await page.getByRole("button", { name: "Send" }).click();
  await expect(transcript.locator("li")).toHaveCount(3);

  // Typed answers until the interviewer closes.
  const feedbackLink = page.getByRole("link", { name: "See my feedback" });
  for (let i = 0; i < 15 && !(await feedbackLink.isVisible()); i++) {
    await expect(answer).toBeEnabled();
    await answer.fill(`Typed answer number ${i + 1} about MLflow and Kubernetes.`);
    await answer.press("Enter");
    await expect(transcript.locator("li")).toHaveCount(5 + i * 2);
  }
  await feedbackLink.click();

  const report = page.getByTestId("report");
  await expect(report).toBeVisible();
  await expect(report).toContainText("Your screening feedback");
  await expect(report).toContainText("five years of experience");

  await page.getByRole("button", { name: "Delete my data" }).click();
  await page.getByRole("button", { name: "Confirm: delete everything" }).click();
  await expect(page.getByTestId("deleted")).toBeVisible();
});
