import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {test} from 'node:test';
import {validateVehicleConfig} from '../web_viewer/public/vehicle-config.js';

const sample = JSON.parse(await readFile(new URL('../autoware/minimal/vehicle.sample.json', import.meta.url), 'utf8'));

test('sample vehicle is valid and dimensions can be changed', () => {
  const input = structuredClone(sample);
  input.vehicle.wheel_base = 3.2;
  assert.equal(validateVehicleConfig(input).vehicle.wheel_base, 3.2);
  assert.equal(sample.vehicle.wheel_base, 2.79);
});

test('reject invalid dimensions, unit changes and unsupported model changes', () => {
  for (const mutate of [
    input => { input.vehicle.wheel_base = 0; },
    input => { input.vehicle.max_steer_angle = NaN; },
    input => { input.vehicle.wheel_tread = '1.5'; },
    input => { input.units.angle = 'deg'; },
    input => { input.simulator.vehicle_model_type = 'unknown'; },
    input => { input.simulator.steer_lim = 1.2; },
  ]) {
    const input = structuredClone(sample);
    mutate(input);
    assert.throws(() => validateVehicleConfig(input));
  }
});
