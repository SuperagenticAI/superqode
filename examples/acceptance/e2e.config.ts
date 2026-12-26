import {web} from '@e2e-dev/web';

const endpoint = process.env.TRIAL_CDP;
export default {
  tests: ["*.e2e.ts"],
  targets: [{
    name: 'web',
    engine: web(endpoint ? {connect: {cdpEndpoint: async () => endpoint}} : {chromiumSandbox: true}),
    app: {url: process.env.TRIAL_URL!}
  }]
};
