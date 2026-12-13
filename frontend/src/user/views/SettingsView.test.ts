import { fireEvent, render, screen } from "@testing-library/vue";
import { expect, it, vi } from "vitest";
import { api } from "@/user/api/client";
import SettingsView from "@/user/views/SettingsView.vue";

vi.mock("@/user/api/client", async (original) => ({
  ...(await original<typeof import("@/user/api/client")>()),
  api: { GET: vi.fn(), PUT: vi.fn() },
}));

const ME = {
  id: 1,
  email: "ana@example.com",
  telegram_chat_id: null,
  email_recipients: [],
  weekly_summary: true,
};

it("shows who is signed in and saves where alerts go", async () => {
  vi.mocked(api.GET).mockImplementation(((path: string) =>
    Promise.resolve({
      data: path === "/api/me" ? ME : { email: true, telegram: false },
    })) as never);
  vi.mocked(api.PUT).mockResolvedValue({
    data: { ...ME, telegram_chat_id: "42", email_recipients: ["a@x.com", "b@x.com"] },
  } as never);
  render(SettingsView);
  expect(await screen.findByText("Signed in as ana@example.com")).toBeTruthy();
  expect(screen.getByText(/no Telegram bot set up/)).toBeTruthy();

  await fireEvent.update(screen.getByPlaceholderText("ana@example.com"), "a@x.com, b@x.com");
  await fireEvent.update(screen.getByPlaceholderText("Your Telegram user id"), " 42 ");
  await fireEvent.click(screen.getByText("Save"));
  expect(api.PUT).toHaveBeenCalledWith("/api/me/settings", {
    body: {
      telegram_chat_id: "42",
      email_recipients: ["a@x.com", "b@x.com"],
      weekly_summary: true,
    },
  });
  expect(await screen.findByText("Saved")).toBeTruthy();
});
