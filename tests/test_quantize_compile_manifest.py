import ast
import unittest
from pathlib import Path
from types import SimpleNamespace


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "skills" / "quantize_compile" / "scripts" / "quantize_compile.py"


def load_function(name):
    tree = ast.parse(SCRIPT.read_text(encoding="utf-8"), filename=str(SCRIPT))
    function = next(
        node
        for node in tree.body
        if isinstance(node, ast.FunctionDef)
        and node.name == name
    )
    namespace = {}
    exec(
        compile(ast.Module(body=[function], type_ignores=[]), str(SCRIPT), "exec"),
        namespace,
    )
    return namespace[name]


def load_manifest_builder():
    return load_function("build_quantization_manifest")


def load_method(class_name, method_name):
    tree = ast.parse(SCRIPT.read_text(encoding="utf-8"), filename=str(SCRIPT))
    class_node = next(
        node
        for node in tree.body
        if isinstance(node, ast.ClassDef) and node.name == class_name
    )
    method = next(
        node
        for node in class_node.body
        if isinstance(node, ast.FunctionDef) and node.name == method_name
    )
    namespace = {}
    exec(
        compile(ast.Module(body=[method], type_ignores=[]), str(SCRIPT), "exec"),
        namespace,
    )
    return namespace[method_name]


def calls_to(method_name):
    tree = ast.parse(SCRIPT.read_text(encoding="utf-8"), filename=str(SCRIPT))
    return [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and (
            isinstance(node.func, ast.Attribute) and node.func.attr == method_name
            or isinstance(node.func, ast.Name) and node.func.id == method_name
        )
    ]


def argument_choices(option_name):
    call = next(
        call
        for call in calls_to("add_argument")
        if call.args
        and isinstance(call.args[0], ast.Constant)
        and call.args[0].value == option_name
    )
    choices = next(
        keyword.value for keyword in call.keywords if keyword.arg == "choices"
    )
    return ast.literal_eval(choices)


def argument_default(option_name):
    call = next(
        call
        for call in calls_to("add_argument")
        if call.args
        and isinstance(call.args[0], ast.Constant)
        and call.args[0].value == option_name
    )
    default = next(
        keyword.value for keyword in call.keywords if keyword.arg == "default"
    )
    return ast.literal_eval(default)


def argument_names():
    return [
        call.args[0].value
        for call in calls_to("add_argument")
        if call.args and isinstance(call.args[0], ast.Constant)
    ]


class QuantizationManifestTests(unittest.TestCase):
    def test_bf16_weights_imply_bf16_activations(self):
        manifest = load_manifest_builder()(
            bf16_activations=False,
            bf16_weights=True,
        )

        self.assertEqual(manifest["activation_precision"], "bfloat16")
        self.assertEqual(manifest["weight_precision"], "bfloat16")
        self.assertEqual(manifest["device"], "modalix")

    def test_int8_configuration_remains_int8(self):
        manifest = load_manifest_builder()(
            bf16_activations=False,
            bf16_weights=False,
        )

        self.assertEqual(manifest["activation_precision"], "int8")
        self.assertEqual(manifest["weight_precision"], "int8")


class SDKDefaultTests(unittest.TestCase):
    def test_onnx_rejects_explicit_input_names(self):
        args = SimpleNamespace(
            input_shapes=None,
            model_format="onnx",
            input_names=["image"],
        )

        with self.assertRaisesRegex(ValueError, "only valid for PyTorch"):
            load_method("ModelProcessor", "__init__")(SimpleNamespace(), args)

    def test_reference_cli_exposes_supported_model_formats(self):
        self.assertEqual(argument_choices("--model_format"), ["onnx", "pytorch"])

    def test_load_model_inherits_gen2_target(self):
        load_calls = calls_to("load_model")

        self.assertEqual(len(load_calls), 1)
        keyword_names = {keyword.arg for keyword in load_calls[0].keywords}
        self.assertNotIn("target", keyword_names)

    def test_reference_cli_uses_source_helpers(self):
        self.assertEqual(len(calls_to("onnx_source")), 1)
        self.assertEqual(len(calls_to("pytorch_source")), 1)
        self.assertEqual(calls_to("ImporterParams"), [])

    def test_onnx_source_infers_types_and_outputs(self):
        onnx_calls = calls_to("onnx_source")

        self.assertEqual(len(onnx_calls), 1)
        keyword_names = {keyword.arg for keyword in onnx_calls[0].keywords}
        self.assertNotIn("dtype_dict", keyword_names)
        self.assertNotIn("input_names", keyword_names)
        self.assertNotIn("output_names", keyword_names)

    def test_output_names_are_not_a_cli_option(self):
        self.assertNotIn("--output_names", argument_names())

    def test_verification_inherits_execution_backend(self):
        self.assertNotIn("--executor", argument_names())
        for execute_call in calls_to("execute"):
            keyword_names = {keyword.arg for keyword in execute_call.keywords}
            self.assertNotIn("use_jax", keyword_names)

    def test_quantize_inherits_mla_and_layout_defaults(self):
        quantize_calls = calls_to("quantize")

        self.assertEqual(len(quantize_calls), 1)
        keyword_names = {keyword.arg for keyword in quantize_calls[0].keywords}
        self.assertNotIn("any_shape_on_mla", keyword_names)
        self.assertNotIn("automatic_layout_conversion", keyword_names)

    def test_type_conversions_on_mla_is_an_opt_in_option(self):
        (option,) = [
            call
            for call in calls_to("add_argument")
            if call.args and getattr(call.args[0], "value", None) == "--type-conversions-on-mla"
        ]
        action = next(keyword.value for keyword in option.keywords if keyword.arg == "action")
        self.assertEqual(ast.literal_eval(action), "store_true")
        quantize_call = calls_to("quantize")[0]
        self.assertNotIn("type_conversions_on_mla", {keyword.arg for keyword in quantize_call.keywords})
        # The option reaches quantize only through the conditional keyword expansion.
        self.assertEqual(len([keyword for keyword in quantize_call.keywords if keyword.arg is None]), 1)

    def test_compile_inherits_tessellation_defaults(self):
        compile_calls = calls_to("compile")

        self.assertEqual(len(compile_calls), 1)
        keyword_names = {keyword.arg for keyword in compile_calls[0].keywords}
        self.assertNotIn("tessellate_parameters", keyword_names)

    def test_reference_cli_exposes_requantization_modes(self):
        self.assertEqual(argument_choices("--requant_mode"), ["sima", "tflite"])
        self.assertEqual(argument_default("--requant_mode"), "sima")

    def test_quantization_config_sets_selected_requantization_mode(self):
        self.assertEqual(len(calls_to("with_requantization_mode")), 1)


if __name__ == "__main__":
    unittest.main()
