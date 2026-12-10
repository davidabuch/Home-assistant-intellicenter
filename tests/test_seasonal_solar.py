"""Seasonal solar guard: replay the actual shipped HA action configuration."""
import unittest

from test_lightweight_schedule import Replay, POOL, OWNS, MASTER, COUNT, GOAL, TARGET, ACTUAL, ROOF

CLEANING = 'binary_sensor.pool_cleaning_active'
PREF = 'input_select.pool_heating_preference'
MANUAL = 'input_boolean.pool_simple_manual_circulation'


class SeasonalSolarTests(unittest.TestCase):
    def replay(self, day='12-10', temp='60', **changes):
        r = Replay(**{POOL:'off', OWNS:'off', ACTUAL:temp, ROOF:'110', TARGET:'90', COUNT:'360', GOAL:'360', **changes})
        r.month_day = day
        return r

    def test_boundaries_all_automatic_start_paths(self):
        for day, temp, blocked in [
            ('10-31','60',False), ('11-01','60',True),
            ('12-31','69.9',True), ('01-01','69.9',True),
            ('02-29','60',True), ('04-01','69.9',True),
            ('04-02','60',False), ('07-15','60',False),
            ('01-15','70',False), ('01-15','70.1',False),
        ]:
            for trigger, time in [('solar_up','10:00:00'), ('tick','12:00:00'),
                                  ('thermal_change','12:00:00'), ('grid_restored','12:00:00'),
                                  ('sanitation_released','12:00:00'), ('reset','08:00:00')]:
                for pref in ['Solar','Eco Heat']:
                    with self.subTest(day=day,temp=temp,trigger=trigger,pref=pref):
                        r = self.replay(day,temp,**{PREF:pref})
                        commands = r.run(trigger,time)
                        self.assertEqual((POOL,'heat') in commands,not blocked)
                        if blocked:
                            self.assertEqual(commands,[])
                            self.assertEqual(r.states[OWNS],'off')

    def test_midnight_debt_still_runs_even_with_cold_water_and_hot_roof(self):
        for trigger in ['midnight','tick','grid_restored','ownership_resumed']:
            r = self.replay(**{COUNT:'100'})
            self.assertIn((POOL,'heat'),r.run(trigger,'01:00:00'))
            self.assertEqual(r.states[OWNS],'on')
        r = self.replay(**{COUNT:'100'})
        self.assertIn((POOL,'heat'),r.run('solar_up','07:00:00') or r.run('tick','07:01:00'))

    def test_quota_completion_and_08_rollover_no_solar_only_retention(self):
        for trigger,time,count in [('tick','06:00:00','359'), ('tick','12:00:00','359'),
                                   ('reset','08:00:00','360')]:
            r = self.replay(**{POOL:'heat',OWNS:'on',COUNT:count})
            self.assertIn((POOL,'off'),r.run(trigger,time))
            self.assertEqual(r.states[OWNS],'off')
            self.assertEqual(r.run('tick','08:01:00'),[])
        r = self.replay(temp='70',**{POOL:'heat',OWNS:'on'})
        self.assertNotIn((POOL,'off'),r.run('reset','08:00:00'))
        r = self.replay(**{POOL:'heat',OWNS:'on',PREF:'Gas'})
        self.assertNotIn((POOL,'off'),r.run('tick','12:00:00'))

    def test_manual_and_confirmed_solar_behavior_preserved(self):
        r = self.replay(**{POOL:'heat', MASTER:'off'})
        self.assertEqual(r.run(),[])
        r = self.replay(**{POOL:'heat'})
        r.ages[POOL] = 30
        self.assertEqual(r.run(),[])
        r = self.replay(**{POOL:'heat',COUNT:'100'})
        self.assertEqual(r.run(),[])
        self.assertEqual(r.states[MANUAL],'on')
        self.assertEqual(r.states[OWNS],'on')
        r = self.replay(**{POOL:'heat',COUNT:'100',MANUAL:'on',OWNS:'on',
                           'binary_sensor.solar_delivery_confirmed':'on'})
        self.assertEqual(r.run('solar_delivery'),[])
        self.assertEqual(r.states[MANUAL],'off')

    def test_live_cleaning_protection_and_start_remain_independent(self):
        r = self.replay(**{CLEANING:'on'})
        self.assertEqual(r.run('tick'),[])
        self.assertIn((POOL,'heat'),r.run('cleaning_idle_start'))
        self.assertEqual(r.states[OWNS],'off')
        r = self.replay(**{CLEANING:'on',MASTER:'off'})
        self.assertEqual(r.run('cleaning_idle_start'),[])
        r = self.replay(day='07-15')
        r.ages[CLEANING] = 19
        self.assertEqual(r.run('tick'),[])

    def test_invalid_temperature_cannot_start_and_existing_safety_stays(self):
        for value in ['unknown','unavailable','nan','0']:
            r = self.replay(temp=value)
            self.assertEqual(r.run(),[])
        for entity,value in [('climate.hot_tub_thermostat','heat'),
                             ('binary_sensor.freeze_protection_active','on'),
                             ('binary_sensor.rpm_guardian_blocks_normal_control','on'),
                             ('switch.sanitation','on'), (MASTER,'off')]:
            r = self.replay(temp='75',**{entity:value})
            self.assertEqual(r.run('solar_up'),[])

    def test_final_start_rechecks_seasonal_temperature(self):
        r = self.replay(temp='70')
        def cool(replay, action):
            if action.get('action') == 'select.select_option':
                replay.states[ACTUAL] = '69'
        r.before_command = cool
        self.assertNotIn((POOL,'heat'),r.run('tick'))
        self.assertEqual(r.states[OWNS],'off')


if __name__ == '__main__':
    unittest.main()
