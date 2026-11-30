import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { TripForm } from "./TripForm";

describe("TripForm", () => {
  it("submits preset origin, destination, load weight, and selected interval", async () => {
    const onSubmit = vi.fn();
    render(<TripForm loading={false} onSubmit={onSubmit} />);

    fireEvent.click(screen.getByRole("button", { name: "Every 10 mi" }));
    fireEvent.click(screen.getByRole("button", { name: "45k lb" }));
    fireEvent.click(screen.getByRole("button", { name: /Analyze Safest Route/i }));

    await waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1));
    const arg = onSubmit.mock.calls[0][0];
    expect(arg.interval_miles).toBe(10);
    expect(arg.load_weight_lb).toBe(45000);
    expect(arg.origin.label).toContain("Chicago");
    expect(arg.destination.label).toContain("Denver");
  });
});
