import "dotenv/config";

import { createApp } from "./app.js";
import { loadConfig } from "./config.js";
import { createEngineClient } from "./engineClient.js";

const config = loadConfig();
const engineClient = createEngineClient(config);
const app = createApp(config, engineClient);

app.listen(config.port, () => {
  console.log(`blastwave-api listening on :${config.port}`);
});
