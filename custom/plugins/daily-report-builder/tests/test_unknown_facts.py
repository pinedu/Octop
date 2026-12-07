import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'skills' / 'daily-report-builder' / 'scripts'))
import build_daily_report as report


class UnknownFactsTest(unittest.TestCase):
    def test_missing_and_verified_zero_have_distinct_output(self):
        summary = {'date': '2026-11-11', 'roster_size': None, '考勤': None,
                   '新增': None, '离场': None, '岗前教育': None, '六项状态': None}
        output = ''.join(report._gb_conclusion(summary, '2026年11月11日'))
        output += ''.join(report._gb_table_check(summary)) + ''.join(report._gb_table_kpi(summary, ''))
        output += ''.join(report._gb_situation(summary)) + ''.join(report._gb_table_indicator(summary)) + report.auto_advice(summary)
        self.assertIn('待核实', output)
        for technical_reason in ('平台未返回', '平台未说明原因', '接口失败', '采集失败', '超时', 'limitations'):
            self.assertNotIn(technical_reason, output)
        for false_claim in ('在册0人', '考勤0人', '新增进场0人', '离场退场0人',
                            '当日无新增进场', '当日无离场', '当日无劳务人员实名制考勤', '全部达标', '0场'):
            self.assertNotIn(false_claim, output)
        summary.update({'roster_size': 0, '考勤': {'count': 0, 'detail': []},
                        '新增': {'count': 0, 'detail': []}, '离场': {'count': 0, 'detail': []}, '岗前教育': []})
        output = ''.join(report._gb_situation(summary))
        self.assertIn('当日无新增进场人员', output)
        self.assertIn('当日无离场退场人员', output)

    def test_missing_indicator_note_does_not_expose_internal_reason(self):
        summary = {'六项状态': [{'name': '实名制打卡', 'status': '未达标', 'note': ''}]}
        output = ''.join(report._gb_table_indicator(summary))
        self.assertIn('待核实', output)
        self.assertNotIn('平台未说明原因', output)
        self.assertEqual(report.G.status_light('未达标')[2], 'bad')
        self.assertNotEqual(report.G.status_light('待核实')[2], 'ok')

    def test_roster_snapshot_is_not_used_to_infer_absent_people(self):
        summary = {'date': '2026-11-11', 'roster_size': 3628,
                   '考勤': {'count': 69, 'detail': [], 'excluded_non_labour': []},
                   '新增': None, '离场': None, '岗前教育': None, '六项状态': None}
        output = ''.join(report._gb_conclusion(summary, '2026年11月11日'))
        output += ''.join(report._gb_table_kpi(summary, '2026年11月11日'))
        self.assertIn('采集时', output)
        self.assertIn('3628条', output)
        self.assertIn('不代表历史在岗人数', output)
        self.assertNotIn('3559', output)
        self.assertNotIn('无打卡记录', output)
        self.assertNotIn('截至2026年11月11日，本项目实名制在册', output)


if __name__ == '__main__':
    unittest.main()
