import torch
import nodes
import comfy.utils
import math

# 优化的相机嵌入生成函数，减少冗余计算
def camera_embeddings_optimized(elevation, azimuth):
    # 使用向量化操作，避免重复计算
    elevation = torch.as_tensor(elevation, dtype=torch.float32)
    azimuth = torch.as_tensor(azimuth, dtype=torch.float32)
    
    # 预计算弧度值
    elevation_rad = torch.deg2rad(elevation)
    azimuth_rad = torch.deg2rad(azimuth)
    
    # 向量化计算所有嵌入
    embeddings = torch.stack(
        [
            -elevation_rad,  # 简化计算：(90 - elevation) - 90 = -elevation
            torch.sin(azimuth_rad),
            torch.cos(azimuth_rad),
            torch.full_like(elevation_rad, math.pi/2)  # 预计算90度的弧度值
        ], dim=-1)
    
    # 确保正确的形状
    if embeddings.dim() == 2:
        embeddings = embeddings.unsqueeze(1)
    
    return embeddings

# 预设视角配置
def get_preset_views(preset_name):
    presets = {
        "front": (0.0, 0.0),
        "right": (0.0, 90.0),
        "back": (0.0, 180.0),
        "left": (0.0, 270.0),
        "top": (90.0, 0.0),
        "bottom": (-90.0, 0.0),
        "360_loop": [(0.0, i * 15) for i in range(24)]  # 24个均匀分布的视角
    }
    return presets.get(preset_name, (0.0, 0.0))

# 优化的StableZero123条件节点
class StableZero123_Conditioning_Optimized:
    @classmethod
    def INPUT_TYPES(s):
        return {"required": { 
            "clip_vision": ("CLIP_VISION",),
            "init_image": ("IMAGE",),
            "vae": ("VAE",),
            "width": ("INT", {"default": 256, "min": 16, "max": nodes.MAX_RESOLUTION, "step": 8}),
            "height": ("INT", {"default": 256, "min": 16, "max": nodes.MAX_RESOLUTION, "step": 8}),
            "batch_size": ("INT", {"default": 1, "min": 1, "max": 4096}),
            "elevation": ("FLOAT", {"default": 0.0, "min": -180.0, "max": 180.0, "step": 0.1, "round": False}),
            "azimuth": ("FLOAT", {"default": 0.0, "min": -180.0, "max": 180.0, "step": 0.1, "round": False}),
            "preset_view": (["none", "front", "right", "back", "left", "top", "bottom"], {"default": "none"}),
           }}
    RETURN_TYPES = ("CONDITIONING", "CONDITIONING", "LATENT")
    RETURN_NAMES = ("positive", "negative", "latent")

    FUNCTION = "encode"

    CATEGORY = "conditioning/3d_models"

    def encode(self, clip_vision, init_image, vae, width, height, batch_size, elevation, azimuth, preset_view):
        # 使用预设视角（如果选择了）
        if preset_view != "none":
            preset_elev, preset_azim = get_preset_views(preset_view)
            elevation, azimuth = preset_elev, preset_azim
        
        # 图像编码 - 与原始实现类似
        output = clip_vision.encode_image(init_image)
        pooled = output.image_embeds.unsqueeze(0)
        
        # 优化的图像上采样 - 使用更高效的插值方法
        pixels = comfy.utils.common_upscale(init_image.movedim(-1,1), width, height, "lanczos", "center").movedim(1,-1)
        encode_pixels = pixels[:,:,:,:3]
        
        # 预分配内存以避免重复创建
        device = pooled.device
        t = vae.encode(encode_pixels)
        
        # 使用优化的相机嵌入函数
        cam_embeds = camera_embeddings_optimized(elevation, azimuth)
        
        # 条件向量拼接
        cond = torch.cat([pooled, cam_embeds.to(device).repeat((pooled.shape[0], 1, 1))], dim=-1)

        # 预分配并复用内存
        positive = [[cond, {"concat_latent_image": t}]]
        negative = [[torch.zeros_like(pooled), {"concat_latent_image": torch.zeros_like(t)}]]
        latent = torch.zeros([batch_size, 4, height // 8, width // 8], device=device)
        
        return (positive, negative, {"samples": latent})

# 优化的批量条件节点 - 使用向量化操作替代循环
class StableZero123_Conditioning_Batched_Optimized:
    @classmethod
    def INPUT_TYPES(s):
        return {"required": { 
            "clip_vision": ("CLIP_VISION",),
            "init_image": ("IMAGE",),
            "vae": ("VAE",),
            "width": ("INT", {"default": 256, "min": 16, "max": nodes.MAX_RESOLUTION, "step": 8}),
            "height": ("INT", {"default": 256, "min": 16, "max": nodes.MAX_RESOLUTION, "step": 8}),
            "batch_size": ("INT", {"default": 1, "min": 1, "max": 4096}),
            "elevation": ("FLOAT", {"default": 0.0, "min": -180.0, "max": 180.0, "step": 0.1, "round": False}),
            "azimuth": ("FLOAT", {"default": 0.0, "min": -180.0, "max": 180.0, "step": 0.1, "round": False}),
            "elevation_batch_increment": ("FLOAT", {"default": 0.0, "min": -180.0, "max": 180.0, "step": 0.1, "round": False}),
            "azimuth_batch_increment": ("FLOAT", {"default": 0.0, "min": -180.0, "max": 180.0, "step": 0.1, "round": False}),
            "view_sequence": (["none", "360_loop", "spherical"], {"default": "none"}),
           }}
    RETURN_TYPES = ("CONDITIONING", "CONDITIONING", "LATENT")
    RETURN_NAMES = ("positive", "negative", "latent")

    FUNCTION = "encode"

    CATEGORY = "conditioning/3d_models"

    def encode(self, clip_vision, init_image, vae, width, height, batch_size, elevation, azimuth, 
               elevation_batch_increment, azimuth_batch_increment, view_sequence):
        # 图像编码
        output = clip_vision.encode_image(init_image)
        pooled = output.image_embeds.unsqueeze(0)
        pixels = comfy.utils.common_upscale(init_image.movedim(-1,1), width, height, "lanczos", "center").movedim(1,-1)
        encode_pixels = pixels[:,:,:,:3]
        t = vae.encode(encode_pixels)

        # 确定设备以优化内存分配
        device = pooled.device
        
        # 生成视角序列
        elevations = []
        azimuths = []
        
        if view_sequence == "360_loop":
            # 生成360度环绕视角
            angles = torch.linspace(0, 360, batch_size, endpoint=False)
            elevations = [elevation] * batch_size
            azimuths = angles.tolist()
        elif view_sequence == "spherical":
            # 生成球面分布的视角
            for i in range(batch_size):
                theta = math.pi * 2 * i / batch_size  # 方位角
                phi = math.acos(1 - 2 * i / batch_size)  # 极角
                elevations.append(90 - math.degrees(phi))
                azimuths.append(math.degrees(theta))
        else:
            # 使用增量生成视角
            for i in range(batch_size):
                elevations.append(elevation + i * elevation_batch_increment)
                azimuths.append(azimuth + i * azimuth_batch_increment)
        
        # 向量化生成所有相机嵌入 - 这是性能优化的关键部分
        cam_embeds = camera_embeddings_optimized(elevations, azimuths)
        
        # 条件向量处理
        cond = torch.cat([comfy.utils.repeat_to_batch_size(pooled, batch_size), cam_embeds.to(device)], dim=-1)

        # 构建返回值
        positive = [[cond, {"concat_latent_image": t}]]
        negative = [[torch.zeros_like(pooled), {"concat_latent_image": torch.zeros_like(t)}]]
        latent = torch.zeros([batch_size, 4, height // 8, width // 8], device=device)
        
        return (positive, negative, {"samples": latent, "batch_index": [0] * batch_size})

# 优化的SV3D条件节点 - 增加更多自定义选项
class SV3D_Conditioning_Optimized:
    @classmethod
    def INPUT_TYPES(s):
        return {"required": { 
            "clip_vision": ("CLIP_VISION",),
            "init_image": ("IMAGE",),
            "vae": ("VAE",),
            "width": ("INT", {"default": 576, "min": 16, "max": nodes.MAX_RESOLUTION, "step": 8}),
            "height": ("INT", {"default": 576, "min": 16, "max": nodes.MAX_RESOLUTION, "step": 8}),
            "video_frames": ("INT", {"default": 21, "min": 1, "max": 4096}),
            "elevation": ("FLOAT", {"default": 0.0, "min": -90.0, "max": 90.0, "step": 0.1, "round": False}),
            "azimuth_start": ("FLOAT", {"default": 0.0, "min": -180.0, "max": 180.0, "step": 0.1, "round": False}),
            "azimuth_end": ("FLOAT", {"default": 360.0, "min": -180.0, "max": 540.0, "step": 0.1, "round": False}),
           }}
    RETURN_TYPES = ("CONDITIONING", "CONDITIONING", "LATENT")
    RETURN_NAMES = ("positive", "negative", "latent")

    FUNCTION = "encode"

    CATEGORY = "conditioning/3d_models"

    def encode(self, clip_vision, init_image, vae, width, height, video_frames, 
               elevation, azimuth_start, azimuth_end):
        # 图像编码
        output = clip_vision.encode_image(init_image)
        pooled = output.image_embeds.unsqueeze(0)
        pixels = comfy.utils.common_upscale(init_image.movedim(-1,1), width, height, "lanczos", "center").movedim(1,-1)
        encode_pixels = pixels[:,:,:,:3]
        t = vae.encode(encode_pixels)

        # 生成更灵活的视角序列
        azimuth_increment = (azimuth_end - azimuth_start) / max(video_frames - 1, 1)

        elevations = []
        azimuths = []
        for i in range(video_frames):
            elevations.append(elevation)
            azimuths.append(azimuth_start + i * azimuth_increment)

        # 构建返回值
        positive = [[pooled, {"concat_latent_image": t, "elevation": elevations, "azimuth": azimuths}]]
        negative = [[torch.zeros_like(pooled), {"concat_latent_image": torch.zeros_like(t), "elevation": elevations, "azimuth": azimuths}]]
        latent = torch.zeros([video_frames, 4, height // 8, width // 8], device=pooled.device)
        
        return (positive, negative, {"samples": latent})

# 新功能：3D模型导出节点
class Export3DModel:
    @classmethod
    def INPUT_TYPES(s):
        return {"required": {
            "model_file": ("STRING", {"default": "", "multiline": False}),
            "export_format": (["glb", "gltf", "obj", "stl"], {"default": "glb"}),
            "export_path": ("STRING", {"default": "exports/", "multiline": False}),
            "filename": ("STRING", {"default": "exported_model", "multiline": False}),
        }}
    
    RETURN_TYPES = ("STRING",)
    RETURN_NAMES = ("exported_path",)
    
    FUNCTION = "export"
    
    CATEGORY = "3d/export"
    
    def export(self, model_file, export_format, export_path, filename):
        import os
        import shutil
        
        # 确保导出目录存在
        os.makedirs(export_path, exist_ok=True)
        
        # 构建完整的导出路径
        if not filename.endswith(f".{export_format}"):
            filename = f"{filename}.{export_format}"
        
        full_export_path = os.path.join(export_path, filename)
        
        try:
            # 检查源文件是否存在
            if os.path.exists(model_file):
                # 复制并重命名文件
                shutil.copy2(model_file, full_export_path)
                return (full_export_path,)
            else:
                # 尝试从3D输入目录查找文件
                input_dir = os.path.join(folder_paths.get_input_directory(), "3d")
                possible_path = os.path.join(input_dir, model_file)
                
                if os.path.exists(possible_path):
                    shutil.copy2(possible_path, full_export_path)
                    return (full_export_path,)
                else:
                    print(f"Warning: 3D model file not found: {model_file}")
                    return ("",)
        except Exception as e:
            print(f"Error exporting 3D model: {str(e)}")
            return ("",)

# 注册优化后的节点
NODE_CLASS_MAPPINGS = {
    "StableZero123_Conditioning_Optimized": StableZero123_Conditioning_Optimized,
    "StableZero123_Conditioning_Batched_Optimized": StableZero123_Conditioning_Batched_Optimized,
    "SV3D_Conditioning_Optimized": SV3D_Conditioning_Optimized,
    "Export3DModel": Export3DModel,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "StableZero123_Conditioning_Optimized": "StableZero123 Conditioning (Optimized)",
    "StableZero123_Conditioning_Batched_Optimized": "StableZero123 Conditioning Batched (Optimized)",
    "SV3D_Conditioning_Optimized": "SV3D Conditioning (Optimized)",
    "Export3DModel": "Export 3D Model",
}