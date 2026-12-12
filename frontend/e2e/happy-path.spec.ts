import path from "node:path";

import { expect, test } from "@playwright/test";

const CV = path.resolve(__dirname, "../../backend/tests/fixtures/cvs/alex_example_ml_engineer.pdf");

test("upload CV, interview by voice and text, get report, delete data", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByText("Your interviewer is an AI")).toBeVisible();
  await page.getByRole("link", { name: "Start a mock interview" }).click();

  await page.getByTestId("cv-input").setInputFiles(CV);
  await expect(page.getByTestId("profile-summary")).toContainText("Machine Learning Engineer");
  await expect(page.getByLabel("Target role")).toHaveValue("ml_engineer");
  await expect(page.getByLabel("Interview type")).toHaveValue("cv_screening");
  await page.getByRole("button", { name: "Start" }).click();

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
