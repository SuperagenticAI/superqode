import {test} from '@e2e-dev/web';
import {expect} from 'e2e';
import cases from './cases.json';

for (const [index, item] of cases.entries()) {
  test(`save and reload ${index + 1}`, async ({app, screen, browser}) => {
    await app.open('/');
    const output = screen.getByTestId(item.output);
    await expect(output).not.toHaveText(item.value);
    await screen.getByTestId(item.input).fill(item.value);
    await screen.getByTestId(item.button).click();
    await browser.reload();
    await expect(output).toHaveText(item.value, {timeout: 2000});
  });
}
