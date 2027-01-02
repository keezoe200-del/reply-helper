"""Builds the exact ComfyUI job for each tool on the VIDEO worker."""
import re

HF = 'https://huggingface.co/Comfy-Org'

ANIMATE_FILES = ('wan_animate_2_int8_convrot.safetensors', 'lightx2v_I2V_14B_480p_cfg_step_distill_rank64_bf16.safetensors', 'clip_vision_h.safetensors', 'Wan2_1_VAE_bf16.safetensors', 'umt5_xxl_fp8_e4m3fn_scaled.safetensors')

OUTFIT_FILES = ('qwen_image_2.1_int8_convrot.safetensors', 'qwen3vl_8b_int8_convrot.safetensors', 'qwen_image_2.1_vae_bf16.safetensors', 'qwen-image-2.1-outfit-swap.safetensors')

OUTFIT_PROMPT = 'Dress the person in image 1 in the outfit shown in image 2. Keep their face, hair, hands, pose and the background exactly the same. Replace everything they wear.'

SCENE_PROMPT = 'Place the person from <image2> into the scene in <image1>. Keep who they are: the same face and features, hair, body shape, outfit and pose. Relight them completely to match the scene: the same light direction, brightness, color and contrast as the scene and any people in it, with matching shadows on the floor and on their body. Their feet on the ground and the right size for the scene. Keep the scene itself the same.'

SCENE_SIZES = {'auto': 0, 'small': 0.45, 'medium': 0.65, 'large': 0.85}

RELIGHT_KEEP = ' Change nothing else: the same people, faces, bodies, poses, outfits and place, with the same sharpness and detail.'

LIGHT_FIXES = {'even': 'Relight this photo with even, natural, flattering light on the people: no dark patches, no blown-out bright spots.', 'shadows': 'Soften the harsh shadows in this photo: gentle, diffused light on the people and the place, with soft natural shadows.', 'skin': 'Fix the colors in this photo: true, natural skin tones with no color cast, no blotches and no odd tints, and natural white balance everywhere.', 'match': 'Relight the people in this photo to match the light of the place around them: the same light direction, brightness, color temperature and contrast as the background, with matching shadows, so they look like they were really there.'}

def light_prompt(fix: str, words: str='') -> str:
    words = re.sub('\\s+', ' ', str(words or '')).strip()[:300]
    return LIGHT_FIXES.get(fix, LIGHT_FIXES['even']) + (f' Also: {words}.' if words else '') + RELIGHT_KEEP

EDIT2511_FILES = ('qwen_image_edit_2511_int8_convrot.safetensors', 'qwen_2.5_vl_7b_fp8_scaled.safetensors', 'qwen_image_vae.safetensors', 'Qwen-Image-Edit-2511-Lightning-4steps-V1.0-bf16.safetensors', 'qwen-image-edit-2511-multiple-angles-lora.safetensors')

ANGLE_VIEWS = {'front': 'front view', 'front-left': 'front-left quarter view', 'left': 'left side view', 'back-left': 'back-left quarter view', 'back': 'back view', 'back-right': 'back-right quarter view', 'right': 'right side view', 'front-right': 'front-right quarter view'}

ANGLE_HEIGHTS = {'eye': 'eye-level shot', 'low': 'low-angle shot', 'above': 'elevated shot', 'high': 'high-angle shot'}

ANGLE_DISTANCES = {'medium': 'medium shot', 'wide': 'wide shot', 'close': 'close-up'}

ANIMATE_STEP_SECS = 10

ANIMATE_KEEP_SECS = 60

ANIMATE_AREA = 480 * 832

ANIMATE_PART = 81

ANIMATE_MOTION = 'A person dancing, background stationary'

WAN_NEG = '色调艳丽，过曝，静态，细节模糊不清，字幕，风格，作品，画作，画面，静止，整体发灰，最差质量，低质量，JPEG压缩残留，丑陋的，残缺的，多余的手指，画得不好的手部，画得不好的脸部，畸形的，毁容的，形态畸形的肢体，手指融合，静止不动的画面，杂乱的背景，三条腿，背景人很多，倒着走'

def animate_dims(w: int, h: int) -> tuple:
    a = min(max(w / h, 9 / 21), 21 / 9) if w and h else 480 / 832
    width = max(256, round((ANIMATE_AREA * a) ** 0.5 / 16) * 16)
    return (width, max(256, round(ANIMATE_AREA / width / 16) * 16))

def more_parts(frames: int, part: int=ANIMATE_PART) -> list:
    full, rest = divmod(max(1, int(frames)), part - 1)
    return ([4 * -(-rest // 4) + 1] if rest else []) + [part] * full

def animate_parts(frames: int, part: int=ANIMATE_PART) -> list:
    frames = max(1, int(frames))
    k = max(0, (frames - 2) // (part - 1))
    first = 4 * -(-(frames - (part - 1) * k - 1) // 4) + 1
    return [max(1, first)] + [part] * k

def animate_workflow(prompt: str, motion: str, picture: str, clip: str, frames: int, width: int, height: int, seed: int, fps: int, cont: str='') -> dict:
    unet, lora, cv, vae, te = (ANIMATE_FILES[0], ANIMATE_FILES[1], ANIMATE_FILES[2], ANIMATE_FILES[3], ANIMATE_FILES[4])
    wf = {'1': {'class_type': 'UNETLoader', 'inputs': {'unet_name': unet, 'weight_dtype': 'default'}}, '2': {'class_type': 'LoraLoaderModelOnly', 'inputs': {'model': ['1', 0], 'lora_name': lora, 'strength_model': 1.0}}, '3': {'class_type': 'CLIPLoader', 'inputs': {'clip_name': te, 'type': 'wan', 'device': 'default'}}, '4': {'class_type': 'CLIPTextEncode', 'inputs': {'clip': ['3', 0], 'text': WAN_NEG}}, '5': {'class_type': 'CLIPTextEncode', 'inputs': {'clip': ['3', 0], 'text': prompt}}, '6': {'class_type': 'CLIPTextEncode', 'inputs': {'clip': ['3', 0], 'text': motion}}, '7': {'class_type': 'CLIPVisionLoader', 'inputs': {'clip_name': cv}}, '8': {'class_type': 'VAELoader', 'inputs': {'vae_name': vae}}, '9': {'class_type': 'LoadImage', 'inputs': {'image': picture}}, '10': {'class_type': 'LoadVideo', 'inputs': {'file': clip}}, '11': {'class_type': 'GetVideoComponents', 'inputs': {'video': ['10', 0]}}, '12': {'class_type': 'CLIPVisionEncode', 'inputs': {'clip_vision': ['7', 0], 'image': ['9', 0], 'crop': 'none'}}, '13': {'class_type': 'ImageFromBatch', 'inputs': {'image': ['11', 0], 'batch_index': 0, 'length': 1}}, '14': {'class_type': 'CLIPVisionEncode', 'inputs': {'clip_vision': ['7', 0], 'image': ['13', 0], 'crop': 'none'}}, '15': {'class_type': 'WanAnimate2Cache', 'inputs': {'model': ['2', 0], 'device': 'gpu', 'dtype': 'int8'}}, '16': {'class_type': 'ModelSamplingSD3', 'inputs': {'model': ['15', 0], 'shift': 5.0}}, '17': {'class_type': 'BasicScheduler', 'inputs': {'model': ['15', 0], 'scheduler': 'simple', 'steps': 6, 'denoise': 1.0}}, '18': {'class_type': 'KSamplerSelect', 'inputs': {'sampler_name': 'lcm'}}}
    if cont:
        wf['19'] = {'class_type': 'LoadImage', 'inputs': {'image': cont}}
    joined = None
    for i, length in enumerate(more_parts(frames) if cont else animate_parts(frames)):
        a, smp, trim, dec, cut, cat = (str(100 + 10 * i + n) for n in range(6))
        wf[a] = {'class_type': 'WanAnimate2ToVideo', 'inputs': {'positive': ['5', 0], 'negative': ['4', 0], 'vae': ['8', 0], 'reference_image': ['9', 0], 'pose_video': ['11', 0], 'clip_vision_output': ['12', 0], 'positive_pose': ['6', 0], 'clip_vision_output_pose': ['14', 0], 'width': width, 'height': height, 'length': length, 'batch_size': 1, 'video_frame_offset': [str(100 + 10 * (i - 1)), 5] if i else 1 if cont else 0, 'pose_strength': 1.0, 'pose_start_percent': 0.0, 'pose_end_percent': 1.0, 'reference_image_strength': 1.0}}
        if i:
            wf[a]['inputs']['continue_motion'] = [str(100 + 10 * (i - 1) + 3), 0]
        elif cont:
            wf[a]['inputs']['continue_motion'] = ['19', 0]
        wf[smp] = {'class_type': 'SamplerCustom', 'inputs': {'model': ['16', 0], 'add_noise': True, 'noise_seed': seed, 'cfg': 1.0, 'positive': [a, 0], 'negative': [a, 1], 'sampler': ['18', 0], 'sigmas': ['17', 0], 'latent_image': [a, 2]}}
        wf[trim] = {'class_type': 'TrimVideoLatent', 'inputs': {'samples': [smp, 0], 'trim_amount': [a, 3]}}
        wf[dec] = {'class_type': 'VAEDecode', 'inputs': {'samples': [trim, 0], 'vae': ['8', 0]}}
        if not i and (not cont):
            joined = [dec, 0]
            continue
        wf[cut] = {'class_type': 'ImageFromBatch', 'inputs': {'image': [dec, 0], 'batch_index': 1, 'length': 4096}}
        if joined is None:
            joined = [cut, 0]
            continue
        wf[cat] = {'class_type': 'ImageBatch', 'inputs': {'image1': joined, 'image2': [cut, 0]}}
        joined = [cat, 0]
    wf['90'] = {'class_type': 'ImageFromBatch', 'inputs': {'image': joined, 'batch_index': 0, 'length': int(frames)}}
    wf['91'] = {'class_type': 'CreateVideo', 'inputs': {'images': ['90', 0], 'fps': float(fps), 'audio': ['11', 1]}}
    wf['92'] = {'class_type': 'SaveVideo', 'inputs': {'video': ['91', 0], 'filename_prefix': 'clip/clip', 'format': 'mp4', 'codec': 'h264'}}
    return wf

def outfit_workflow(person: str, outfit: str, prompt: str, seed: int, lora: bool=True, lora_name: str='', steps: int=25) -> dict:
    unet, te, vae, lora_file = OUTFIT_FILES
    wf = {'1': {'class_type': 'UNETLoader', 'inputs': {'unet_name': unet, 'weight_dtype': 'default'}}, '2': {'class_type': 'LoraLoaderModelOnly', 'inputs': {'model': ['1', 0], 'lora_name': lora_name or lora_file, 'strength_model': 1.0}}, '3': {'class_type': 'CLIPLoader', 'inputs': {'clip_name': te, 'type': 'qwen_image', 'device': 'default'}}, '4': {'class_type': 'VAELoader', 'inputs': {'vae_name': vae}}, '5': {'class_type': 'LoadImage', 'inputs': {'image': person}}, '6': {'class_type': 'LoadImage', 'inputs': {'image': outfit}}, '7': {'class_type': 'TextEncodeQwenImage21', 'inputs': {'clip': ['3', 0], 'prompt': prompt, 'negative_prompt': '', 'vae': ['4', 0], 'resolution': 0, 'images.image_1': ['5', 0], 'images.image_2': ['6', 0]}}, '8': {'class_type': 'KSampler', 'inputs': {'model': ['2', 0], 'seed': seed, 'steps': steps, 'cfg': 1.0, 'sampler_name': 'euler', 'scheduler': 'simple', 'positive': ['7', 0], 'negative': ['7', 1], 'latent_image': ['7', 2], 'denoise': 1.0}}, '9': {'class_type': 'VAEDecode', 'inputs': {'samples': ['8', 0], 'vae': ['4', 0]}}, '10': {'class_type': 'SaveImage', 'inputs': {'images': ['9', 0], 'filename_prefix': 'clip/outfit'}}}
    if not lora:
        del wf['2']
        wf['8']['inputs']['model'] = ['1', 0]
        wf['10']['inputs']['filename_prefix'] = 'clip/scene'
    return wf

def person_on_canvas(person: bytes, scene: bytes, share: float) -> bytes:
    import io
    try:
        from PIL import Image
        sw, sh = Image.open(io.BytesIO(scene)).size
        p = Image.open(io.BytesIO(person)).convert('RGB')
        h = max(32, int(sh * share))
        w = max(16, int(p.width * h / p.height))
        if w > sw:
            w, h = (sw, max(32, int(p.height * sw / p.width)))
        canvas = Image.new('RGB', (sw, sh), (128, 128, 128))
        canvas.paste(p.resize((w, h), Image.LANCZOS), ((sw - w) // 2, sh - h))
        buf = io.BytesIO()
        canvas.save(buf, 'JPEG', quality=93)
        return buf.getvalue()
    except Exception:
        return person

def edit_workflow(picture: str, prompt: str, seed: int) -> dict:
    wf = angles_workflow(picture, 'front', 'eye', 'medium', seed)
    del wf['5']
    wf['15']['inputs']['model'] = ['4', 0]
    wf['10']['inputs']['prompt'] = prompt
    wf['17']['inputs']['filename_prefix'] = 'clip/edit'
    return wf

def angles_workflow(picture: str, view: str, height: str, distance: str, seed: int, extra: str='') -> dict:
    unet, te, vae, lightning, angles = EDIT2511_FILES
    prompt = f'<sks> {ANGLE_VIEWS[view]} {ANGLE_HEIGHTS[height]} {ANGLE_DISTANCES[distance]}'
    extra = re.sub('\\s+', ' ', extra or '').strip()
    if extra:
        prompt += '. ' + extra
    return {'1': {'class_type': 'UNETLoader', 'inputs': {'unet_name': unet, 'weight_dtype': 'default'}}, '2': {'class_type': 'ModelSamplingAuraFlow', 'inputs': {'model': ['1', 0], 'shift': 3.1}}, '3': {'class_type': 'CFGNorm', 'inputs': {'model': ['2', 0], 'strength': 1.0}}, '4': {'class_type': 'LoraLoaderModelOnly', 'inputs': {'model': ['3', 0], 'lora_name': lightning, 'strength_model': 1.0}}, '5': {'class_type': 'LoraLoaderModelOnly', 'inputs': {'model': ['4', 0], 'lora_name': angles, 'strength_model': 0.9}}, '6': {'class_type': 'CLIPLoader', 'inputs': {'clip_name': te, 'type': 'qwen_image', 'device': 'default'}}, '7': {'class_type': 'VAELoader', 'inputs': {'vae_name': vae}}, '8': {'class_type': 'LoadImage', 'inputs': {'image': picture}}, '9': {'class_type': 'FluxKontextImageScale', 'inputs': {'image': ['8', 0]}}, '10': {'class_type': 'TextEncodeQwenImageEditPlus', 'inputs': {'clip': ['6', 0], 'prompt': prompt, 'vae': ['7', 0], 'image1': ['9', 0]}}, '11': {'class_type': 'TextEncodeQwenImageEditPlus', 'inputs': {'clip': ['6', 0], 'prompt': '', 'vae': ['7', 0], 'image1': ['9', 0]}}, '12': {'class_type': 'FluxKontextMultiReferenceLatentMethod', 'inputs': {'conditioning': ['10', 0], 'reference_latents_method': 'index_timestep_zero'}}, '13': {'class_type': 'FluxKontextMultiReferenceLatentMethod', 'inputs': {'conditioning': ['11', 0], 'reference_latents_method': 'index_timestep_zero'}}, '14': {'class_type': 'VAEEncode', 'inputs': {'pixels': ['9', 0], 'vae': ['7', 0]}}, '15': {'class_type': 'KSampler', 'inputs': {'model': ['5', 0], 'seed': seed, 'steps': 4, 'cfg': 1.0, 'sampler_name': 'euler', 'scheduler': 'simple', 'positive': ['12', 0], 'negative': ['13', 0], 'latent_image': ['14', 0], 'denoise': 1.0}}, '16': {'class_type': 'VAEDecode', 'inputs': {'samples': ['15', 0], 'vae': ['7', 0]}}, '17': {'class_type': 'SaveImage', 'inputs': {'images': ['16', 0], 'filename_prefix': 'clip/angle'}}}
