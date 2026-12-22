import type { StorybookConfig } from "@storybook/react-vite";

const config: StorybookConfig = {
  stories: ["../src/**/*.stories.@(ts|tsx)"],
  addons: [
    // Storybook 9+ ships controls, actions, viewport, backgrounds and interactions in its
    // core; docs (autodocs) is the one essential that stayed an addon.
    "@storybook/addon-docs",
    "@storybook/addon-a11y",
    "@storybook/addon-links",
  ],
  framework: {
    name: "@storybook/react-vite",
    options: {},
  },
  core: { disableTelemetry: true },
  docs: { autodocs: "tag" },
};

export default config;
