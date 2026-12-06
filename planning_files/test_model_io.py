from __future__ import annotations

import unittest

from growth_agent.model_io import response_json_object, response_text_parts


class Value:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)


class ModelIOTests(unittest.TestCase):
    def test_excludes_gemini_thought_parts_from_terminal_text(self) -> None:
        response = Value(candidates=[Value(content=Value(parts=[
            Value(text="I will now produce the plan.", thought=True),
            Value(text='{"plan_version":"growth-plan-v1"}'),
        ]))])

        self.assertEqual(response_text_parts(response), '{"plan_version":"growth-plan-v1"}')
        self.assertEqual(response_json_object(response), {"plan_version": "growth-plan-v1"})

    def test_prefers_vertex_parsed_json_over_text_parts(self) -> None:
        response = Value(
            parsed={"plan_version": "growth-plan-v1"},
            candidates=[Value(content=Value(parts=[Value(text='{"wrong": true}')]))],
        )

        self.assertEqual(response_json_object(response), {"plan_version": "growth-plan-v1"})

    def test_rejects_function_calls_even_when_parsed_json_exists(self) -> None:
        response = Value(
            parsed={"plan_version": "growth-plan-v1"},
            candidates=[Value(content=Value(parts=[Value(
                function_call=Value(name="run_opportunity_analysis"),
            )]))],
        )

        with self.assertRaisesRegex(ValueError, "tool calls"):
            response_json_object(response)


if __name__ == "__main__":
    unittest.main()
