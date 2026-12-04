# turns the simulation results into numbers and graphs. nothing in here changes the satellite
import numpy as np
import matplotlib.pyplot as plt
import ADCS
from ADCS.helpers.math_helpers import rot_mat

import settings
import solar_power

coil_names = ['+x', '-x', '+y', '-y', '-z']


# gets a table out of the results, one row per time step
def table(results, name):
    values = np.asarray(getattr(results, name)())
    return values[0] if values.ndim == 3 else values


# adds up watts over time to get energy
def watt_hours(watts, seconds_per_step):
    return np.sum(watts, axis=0) * seconds_per_step / 3600


# works out everything we want to know from the two simulations
def analyse_results(wait_results, results, mode_history):
    run = results.first()
    states = table(results, 'stack_state')              # spin (3) and orientation (4)
    commands = table(results, 'stack_control')          # what each coil was told to do
    times = np.asarray(results.stack_time()).reshape(-1)        # seconds
    modes = np.array(mode_history)                      # 'detumble' or 'pointing' at every step

    summary = {'times': times, 'commands': commands, 'modes': modes}
    summary['spin'] = np.degrees(np.linalg.norm(states[:, 0:3], axis=1))      # deg/s
    summary['start'] = int(np.argmax(modes == 'pointing')) if np.any(modes == 'pointing') else None

    # pointing error: the angle between the side we're steering and where it should point
    # target is where we want to point, face is where we actually point (both in the star frame)
    error = []
    for step in range(len(times)):
        target = run.target_hist[step][1:4]
        face = rot_mat(states[step, 3:7]) @ run.boresight_hist[step]
        cosine = np.dot(face, target) / (np.linalg.norm(face) * np.linalg.norm(target))
        error.append(np.degrees(np.arccos(np.clip(cosine, -1, 1))))
    summary['error'] = np.array(error)

    # coil power grows with the square of the strength: half strength = a quarter of the power
    summary['coil_power'] = settings.coil_power_at_max_dipole * (commands / settings.coil_max_dipole) ** 2
    summary['adcs_power'] = np.sum(summary['coil_power'], axis=1) + settings.electronics_power

    # solar panels (folded while detumbling, they stay open once they've opened)
    summary['panels_open'] = np.zeros(len(times), dtype=bool)
    if settings.panels_open_after_detumble and summary['start'] is not None:
        summary['panels_open'][summary['start']:] = True
    by_panel, summary['sunlit'] = solar_power.panel_power(states, run.os_hist, summary['panels_open'])
    summary['solar_by_panel'] = by_panel
    summary['solar'] = np.sum(by_panel, axis=1)
    summary['used'] = summary['adcs_power'] + settings.other_loads_power
    summary['net'], summary['battery'] = solar_power.battery_history(summary['solar'], summary['used'])

    # for comparison: the wait, with panels folded and the satellite tumbling
    wait_states = table(wait_results, 'stack_state')
    summary['spin_after_wait'] = np.degrees(np.linalg.norm(wait_results.first().state_hist[-1].w))
    wait_power, wait_sunlit = solar_power.panel_power(wait_states, wait_results.first().os_hist,
                                                      np.zeros(len(wait_states), dtype=bool))
    summary['folded_power'] = np.sum(wait_power, axis=1)[wait_sunlit]
    return summary


def pass_fail(ok):
    return 'PASS' if ok else 'FAIL'


def print_summary(summary, orbit):
    start = summary['start']
    time_step = settings.time_step
    modes = summary['modes']

    print('\n=== DEPLOYMENT WAIT (ADCS off, 0 W) ===')
    print('wait                    : %.0f s, spin %.2f -> %.2f deg/s' % (
        settings.deployment_wait, settings.tumble_rate, summary['spin_after_wait']))

    print('\n=== DETUMBLE ===')
    if start is None:
        print('detumble did NOT finish within %.0f s   [FAIL]' % settings.end_time)
    else:
        minutes = summary['times'][start] / 60
        print('detumbled (< %.1f deg/s) : %.1f min after the ADCS turned on   [need <= %.0f min: %s]' % (
            settings.detumble_done_rate, minutes, settings.max_detumble_minutes,
            pass_fail(minutes <= settings.max_detumble_minutes)))

        error = summary['error'][start:]
        good = np.mean(error < settings.required_within_degrees)
        settled = summary['error'][summary['times'] >= summary['times'][start] + 900]
        print('\n=== POINTING at %s (after detumble) ===' % settings.pointing_target)
        print('median error            : %.1f deg' % np.median(error))
        print('90%% of the time below   : %.1f deg' % np.percentile(error, 90))
        print('within %.0f deg           : %.0f %% of the time   [need >= %.0f %%: %s]' % (
            settings.required_within_degrees, 100 * good, 100 * settings.required_fraction,
            pass_fail(good >= settings.required_fraction)))
        if len(settled) > 0:
            print('worst after settling    : %.1f deg (ignores the first 15 min of pointing)' % np.max(settled))
        print('spin rate at the end    : %.2f deg/s' % summary['spin'][-1])
        print('mode changes            : %d (should be 1: detumble -> pointing)' % np.sum(modes[1:] != modes[:-1]))

    print('\n=== ISS ORBIT ===')
    print('altitude %.0f km, inclination %.2f deg, one orbit = %.1f min' % (
        np.linalg.norm(orbit.R) - 6378.137, np.degrees(orbit.inclination), orbit.orbital_period / 60))

    power = summary['adcs_power']
    detumbling = modes == 'detumble'
    pointing = modes == 'pointing'
    print('\n=== POWER (5 coils, placeholder coil numbers) ===')
    print('average, whole run      : %.4f W' % np.mean(power))
    print('peak                    : %.4f W' % np.max(power))
    if np.any(detumbling):
        print('average while detumbling: %.4f W' % np.mean(power[detumbling]))
    if np.any(pointing):
        print('average while pointing  : %.4f W' % np.mean(power[pointing]))
    print('energy: detumble %.4f Wh + pointing %.4f Wh = %.4f Wh' % (
        watt_hours(power[detumbling], time_step), watt_hours(power[pointing], time_step), watt_hours(power, time_step)))
    print('per-coil energy (Wh)    : ' + ', '.join(
        '%s coil %.4f' % pair for pair in zip(coil_names, watt_hours(summary['coil_power'], time_step))))

    sunlit = summary['sunlit']
    open_and_sunlit = summary['panels_open'] & sunlit
    print('\n=== SOLAR PANELS AND BATTERY (filler panel, battery and load numbers) ===')
    print('time in sunlight        : %.0f %%' % (100 * np.mean(sunlit)))
    if len(summary['folded_power']) > 0:
        print('folded and tumbling     : %.2f W average while in sunlight' % np.mean(summary['folded_power']))
    if np.any(open_and_sunlit):
        print('open and pointing       : %.2f W average while in sunlight' % np.mean(summary['solar'][open_and_sunlit]))
    print('average, sun and shadow : %.2f W made, %.2f W used' % (np.mean(summary['solar']), np.mean(summary['used'])))
    for label, steps in [('charge rate in sunlight ', sunlit), ('rate in shadow          ', ~sunlit)]:
        if np.any(steps):
            watts = np.mean(summary['net'][steps])
            print('%s: %+.2f W = %+.1f %% of the battery per hour' % (label, watts, 100 * watts / settings.battery_capacity))
    print('battery gain per orbit  : %+.2f Wh (before the battery is full)' % (
        np.mean(summary['net']) * orbit.orbital_period / 3600))
    print('battery level           : %.0f %% -> %.0f %%' % (100 * settings.battery_start, 100 * summary['battery'][-1]))
    print('energy per panel (Wh)   : ' + ', '.join(
        '%s panel %.2f' % pair for pair in zip(solar_power.panel_names, watt_hours(summary['solar_by_panel'], time_step))))


# sets up one graph, with a dashed line where pointing starts
def new_plot(axis, title, ylabel, summary):
    axis.set_title(title)
    axis.set_ylabel(ylabel)
    axis.grid(True)
    if summary['start'] is not None:
        axis.axvline(summary['times'][summary['start']], color='k', linestyle='--', linewidth=1)   # pointing starts


def make_plots(summary):
    times = summary['times']

    # top and bottom are the two graphs in each window
    # window 1: how the satellite moves
    figure, (top, bottom) = plt.subplots(2, 1, figsize=(9, 6), sharex=True)
    new_plot(top, 'Pointing error (before the dashed line: still detumbling)', 'deg', summary)
    top.plot(times, summary['error'])
    top.axhline(settings.required_within_degrees, color='r', linestyle=':')
    new_plot(bottom, 'Spin rate', 'deg/s', summary)
    bottom.plot(times, summary['spin'])
    bottom.set_xlabel('time [s]')

    # window 2: the coils
    figure, (top, bottom) = plt.subplots(2, 1, figsize=(9, 6), sharex=True)
    new_plot(top, 'Coil power (all 5 together)', 'W', summary)
    top.plot(times, summary['adcs_power'])
    new_plot(bottom, 'Coil commands', 'A*m^2', summary)
    bottom.plot(times, summary['commands'], label=coil_names)
    bottom.legend(ncol=5)
    bottom.set_xlabel('time [s]')

    # window 3: power and battery
    figure, (top, bottom) = plt.subplots(2, 1, figsize=(9, 6), sharex=True)
    new_plot(top, 'Solar power (zero = in Earth shadow)', 'W', summary)
    top.plot(times, summary['solar'], label='made')
    top.plot(times, summary['used'], label='used')
    top.legend()
    new_plot(bottom, 'Battery', '%', summary)
    bottom.plot(times, 100 * summary['battery'])
    bottom.set_xlabel('time [s]')

    plt.show()
