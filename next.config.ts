import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Bundling the Firestore client breaks its protobuf types (REST calls fail with
  // "toProto3JSON: don't know how to convert value"), so it loads from node_modules.
  serverExternalPackages: ["@google-cloud/firestore"],
  htmlLimitedBots: /WhatsApp|facebookexternalhit|Facebot|Twitterbot|TelegramBot|Slackbot|Discordbot|LinkedInBot|curl/i,
  webpack: (config) => {
    config.resolve.alias = {
      ...config.resolve.alias,
      "preact$": "react",
      "preact/hooks$": "react",
    };

    return config;
  },
};

export default nextConfig;
