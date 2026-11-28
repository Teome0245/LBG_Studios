import os
import sys
import torch
from safetensors.torch import load_file
import comfy.sd
from PIL import Image

def main():
    print("=== DÉCODEUR VAE SVD LIA LBG STUDIOS ===")
    
    latent_file = r"output\latents\Lia_Gynoid_SVD_Latent_00001_.latent"
    ckpt_path = r"models\checkpoints\svd_xt_1_1.safetensors"
    
    if not os.path.exists(latent_file):
        print(f"Erreur: {latent_file} introuvable !")
        return
    if not os.path.exists(ckpt_path):
        print(f"Erreur: {ckpt_path} introuvable !")
        return
        
    print(f"1. Chargement du VAE depuis {ckpt_path}...")
    res = comfy.sd.load_checkpoint_guess_config(ckpt_path, output_vae=True, output_clip=False, output_model=False)
    vae = res[2]
    
    print(f"2. Chargement du tenseur latent ({latent_file})...")
    latent_data = load_file(latent_file)
    if "latent_tensor" in latent_data:
        samples = latent_data["latent_tensor"]
    elif "samples" in latent_data:
        samples = latent_data["samples"]
    else:
        # Prendre le premier tenseur non vide
        for k, v in latent_data.items():
            if v.numel() > 0:
                samples = v
                break
    print(f"   Shape du latent : {samples.shape}") # [25, 4, 128, 72]
    
    # 3. Alignement strict sur CPU pour éliminer tout conflit device PyTorch
    print("3. Alignement VAE + Latent sur CPU (32 Go RAM)...")
    device = torch.device("cpu")
    vae.first_stage_model.to(device)
    vae.device = device
    vae.output_device = device
    samples = samples.to(device)
    
    print("4. Décodage VAE des 25 frames en cours...")
    with torch.no_grad():
        images = vae.decode(samples)
    print(f"   Décodage terminé avec succès ! Shape images : {images.shape}")
    
    # 5. Export des frames et de l'animation
    out_dir = r"output\lia_gynoid_frames"
    os.makedirs(out_dir, exist_ok=True)
    pil_images = []
    
    print(f"5. Sauvegarde des 25 frames dans {out_dir}...")
    for i in range(images.shape[0]):
        img_np = (images[i].cpu().numpy() * 255.0).clip(0, 255).astype("uint8")
        pil_img = Image.fromarray(img_np)
        frame_name = os.path.join(out_dir, f"frame_{i:02d}.png")
        pil_img.save(frame_name)
        pil_images.append(pil_img)
        
    # Animation WEBP (12 FPS = ~83ms par frame)
    webp_path = r"output\Lia_Gynoid_Assembly_Final.webp"
    pil_images[0].save(
        webp_path,
        save_all=True,
        append_images=pil_images[1:],
        duration=83,
        loop=0
    )
    print(f"\n==========================================")
    print(f"SUCCÈS ! Vidéo finale disponible :")
    print(f"-> {os.path.abspath(webp_path)}")
    print(f"Frames PNG : {os.path.abspath(out_dir)}")
    print(f"==========================================")

if __name__ == "__main__":
    main()
