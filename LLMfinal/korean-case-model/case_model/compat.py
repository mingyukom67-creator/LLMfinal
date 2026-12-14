"""Transformers 5의 LlamaConfig 검사와 Kanana의 명시적 head_dim 호환.

상위 이슈: https://github.com/huggingface/transformers/issues/46082
공식 Kanana 설정은 hidden_size=1792, heads=24, head_dim=128이다.
Q/O 투영은 이 조합을 지원한다. 모델 설정값이나 가중치는 변경하지 않는다.
"""


def enable_kanana_compatibility():
    from transformers import LlamaConfig

    validators = getattr(LlamaConfig, "__class_validators__", None)
    if validators is None:
        return  # Transformers 4에는 해당 검사가 없다.
    for i, validator in enumerate(validators):
        if validator.__name__ != "validate_architecture":
            continue
        if getattr(validator, "_kanana_compatible", False):
            return

        def validate_architecture(config, original=validator):
            if (config.hidden_size, config.num_attention_heads, config.num_key_value_heads, config.head_dim) == (1792, 24, 8, 128):
                return
            return original(config)

        validate_architecture._kanana_compatible = True
        validators[i] = validate_architecture

