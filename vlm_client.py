"""
VLM (Vision Language Model) client for Google Cloud Run.
Uses OpenAI-compatible /v1/chat/completions endpoint.
"""
import base64
import json
import re
import requests
import os
import subprocess
import logging
from typing import Dict, Optional, Literal

# ─── Logger setup ────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.DEBUG,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.StreamHandler()
    ]
)
logger = logging.getLogger("VLMClient")
# ─────────────────────────────────────────────────────────────────────────────

CLOUD_RUN_URL = "https://qwen3-vl-service-bqvwxg2cvq-uk.a.run.app"

def get_identity_token():
    """
    Récupère le token d'authentification Google Cloud.
    - Sur Cloud Run : utilise le metadata server (pas besoin de gcloud)
    - En local Windows : utilise gcloud.cmd
    - En local Linux/Mac : utilise gcloud
    """
    
    # Sur Cloud Run, la variable K_SERVICE est toujours définie
    if os.getenv("K_SERVICE"):
        # On est sur Cloud Run → metadata server
        audience = os.getenv("VLM_URL", "").split("/v1/")[0]  # extrait l'URL de base
        url = "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/identity"
        headers = {"Metadata-Flavor": "Google"}
        params = {"audience": audience}
        
        response = requests.get(url, headers=headers, params=params)
        response.raise_for_status()
        return response.text.strip()
    
    # En local → utilise gcloud
    gcloud_cmd = "gcloud.cmd" if os.name == "nt" else "gcloud"
    result = subprocess.run(
        [gcloud_cmd, "auth", "print-identity-token"],
        capture_output=True, text=True, shell=(os.name == "nt")
    )
    token = result.stdout.strip()
    if not token:
        raise Exception(
            "Impossible de récupérer le token Google Cloud.\n"
            "Lance 'gcloud auth login' dans ton terminal d'abord."
        )
    return token

def clean_json_response(raw: str) -> str:
    """
    Strip markdown code fences and whitespace from a model response.
    Handles:
      - ```json\\n{...}\\n```
      - ```\\n{...}\\n```
      - Plain JSON
    """
    # Remove ```json ... ``` or ``` ... ```
    cleaned = re.sub(r"```(?:json)?\s*", "", raw)
    cleaned = cleaned.replace("```", "").strip()
    return cleaned


class VLMClient:
    """Client for Google Cloud Run vLLM endpoint (Qwen3-VL)."""

    def __init__(self, url: str = CLOUD_RUN_URL + "/v1/chat/completions", api_key: Optional[str] = None, skip_auth: bool = False):
        """
        Initialize VLM client.

        Args:
            url: Cloud Run endpoint URL (default: /v1/chat/completions)
            api_key: Optional Bearer token. If not provided, auto-retrieved via gcloud.
            skip_auth: If True, skip authentication entirely (for public endpoints).
        """
        self.url = url
        self.skip_auth = skip_auth

        # Priority: explicit api_key > env variable > auto gcloud token
        if skip_auth:
            self.api_key = None
            logger.info("🔑 Skipping authentication (public endpoint)")
        elif api_key:
            self.api_key = api_key
            logger.info("🔑 Using provided API key")
        else:
            env_key = os.getenv("VLM_API_KEY") or os.getenv("VALIDATOR_API_KEY")
            if env_key:
                self.api_key = env_key
                logger.info("🔑 Using API key from environment variable")
            else:
                self.api_key = get_identity_token()
                logger.info("🔑 Using auto-retrieved Google Identity Token")

        logger.info("🚀 VLMClient initialized — endpoint: %s", self.url)

    def _build_prompt(self, detection_type: str) -> str:
        """Build the extraction prompt for the given detection type."""
        if detection_type == "face":
            return (
                "Analyze this face image and extract the following attributes.\n"
                "Return ONLY a valid JSON object with these exact keys, no markdown, no explanation:\n"
                "{\n"
                '  "sexe": "male or female",\n'
                '  "age": "age range like 25-34",\n'
                '  "teint_de_peau": "skin tone description",\n'
                '  "coiffure": "hairstyle description",\n'
                '  "barbe": "yes or no",\n'
                '  "moustache": "yes or no",\n'
                '  "chapeau": "yes or no",\n'
                '  "capuche": "yes or no",\n'
                '  "masque": "yes or no",\n'
                '  "lunettes": "yes or no"\n'
                "}"
            )
        elif detection_type == "body":
            return (
                "Analyze this person's clothing and extract attributes.\n"
                "Return ONLY a valid JSON object with these exact keys, no markdown, no explanation:\n"
                "{\n"
                '  "couleur_haut": "color of upper clothing",\n'
                '  "type_haut": "type of upper clothing",\n'
                '  "couleur_bas": "color of lower clothing",\n'
                '  "type_bas": "type of lower clothing",\n'
                '  "sac": "yes or no",\n'
                '  "parapluie": "yes or no"\n'
                "}"
            )
        elif detection_type == "car":
            return (
                "Analyze this vehicle image and extract attributes.\n"
                "Return ONLY a valid JSON object with these exact keys, no markdown, no explanation:\n"
                "{\n"
                '  "type_de_vehicule": "vehicle type",\n'
                '  "marque": "brand",\n'
                '  "couleur": "color"\n'
                "}"
            )
        else:
            return "Analyze this image and return a JSON description of what you see."

    def get_attributes(
        self,
        image_base64: str,
        detection_type: Literal["car", "body", "face"],
        bbox: Optional[Dict] = None
    ) -> Dict:
        """
        Extract visual attributes from an image using Cloud Run vLLM endpoint.

        Args:
            image_base64: Base64 encoded image string
            detection_type: "car", "body", or "face"
            bbox: Optional bounding box (unused)

        Returns:
            Dict with keys: success (bool), content (dict with detection_type + attributes)
        """
        logger.info("📸 get_attributes called — detection_type=%s, image_base64 length=%d",
                    detection_type, len(image_base64))

        prompt = self._build_prompt(detection_type)

        payload = {
            "model": "Qwen/Qwen3-VL-2B-Instruct",
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": f"data:image/jpeg;base64,{image_base64}"
                            }
                        },
                        {
                            "type": "text",
                            "text": prompt
                        }
                    ]
                }
            ],
            "max_tokens": 500,  # Valeur originale
            "temperature": 0.1  # Valeur originale
        }

        headers = {
            "Content-Type": "application/json"
        }

        # Ajouter l'authentification seulement si nécessaire
        if not self.skip_auth and self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        logger.debug("📤 Sending request to: %s", self.url)

        try:
            response = requests.post(
                self.url,
                json=payload,
                headers=headers,
                timeout=None  # ⚡ PAS DE TIMEOUT - comportement original
            )

            logger.info("📥 Response status: %d", response.status_code)

            response.raise_for_status()
            resp_json = response.json()

            if "choices" not in resp_json or len(resp_json["choices"]) == 0:
                logger.error("❌ Unexpected response format: %s", resp_json)
                return {}

            raw_content = resp_json["choices"][0].get("message", {}).get("content", "")
            logger.debug("📝 Raw model response:\n%s", raw_content)

            # Clean markdown fences
            cleaned = clean_json_response(raw_content)
            logger.debug("🧹 Cleaned response:\n%s", cleaned)

            try:
                attributes_json = json.loads(cleaned)
                logger.info("✅ JSON parsed successfully — keys: %s", list(attributes_json.keys()))

                # ⚡ CORRECTION: Accepter les attributs directs ou imbriqués
                if not attributes_json:
                    logger.warning("⚠️ VLM returned empty JSON, using fallback")
                    return self._get_fallback_attributes(detection_type)

                # Si les attributs sont déjà au format direct (pas de clé "attributes")
                if "attributes" not in attributes_json:
                    logger.info("✅ Using direct attributes format")
                    return {
                        "success": True,
                        "content": {
                            "detection_type": detection_type,
                            "attributes": attributes_json
                        }
                    }

                # Si les attributs sont imbriqués sous la clé "attributes"
                if not attributes_json.get("attributes"):
                    logger.warning("⚠️ VLM returned empty attributes, using fallback")
                    return self._get_fallback_attributes(detection_type)

                return {
                    "success": True,
                    "content": {
                        "detection_type": detection_type,
                        "attributes": attributes_json["attributes"]
                    }
                }
            except json.JSONDecodeError as e:
                logger.error("❌ JSON parse error: %s", e)
                logger.error("❌ Cleaned content was:\n%s", cleaned)
                # ⚡ OPTIMISATION: Fallback si JSON invalide
                return self._get_fallback_attributes(detection_type)

        except requests.exceptions.Timeout:
            logger.error("⏱️ Request timed out")
            return self._get_fallback_attributes(detection_type)
        except requests.exceptions.HTTPError as e:
            logger.error("❌ HTTP error: %s — Response: %s", e, response.text[:200])
            return self._get_fallback_attributes(detection_type)
        except requests.exceptions.RequestException as e:
            logger.error("❌ Request error: %s", e)
            return self._get_fallback_attributes(detection_type)

    def _get_fallback_attributes(self, detection_type: str) -> Dict:
        """
        Fallback attributes when VLM fails or times out.
        Returns minimal attributes based on detection type.
        """
        logger.info("🔄 Using fallback attributes for %s", detection_type)

        fallback_attrs = {
            "body": {
                "couleur_vêtement_du_haut": "inconnu",
                "type_vêtement_du_haut": "inconnu",
                "couleur_vêtement_du_bas": "inconnu",
                "type_vêtement_du_bas": "inconnu",
                "porte_sac": False,
                "porte_parapluie": False
            },
            "face": {
                "sexe": "inconnu",
                "age": "inconnu",
                "teint_de_peau": "inconnu",
                "coiffure": "inconnu",
                "barbe": False,
                "moustache": False,
                "chapeau": False,
                "capuche": False,
                "masque": False,
                "lunettes": False
            },
            "car": {
                "type": "inconnu",
                "couleur": "inconnu",
                "marque": "inconnu"
            }
        }

        return {
            "success": True,
            "content": {
                "detection_type": detection_type,
                "attributes": fallback_attrs.get(detection_type, {})
            }
        }

    def normalize_body_attributes_fr(self, attributes: dict) -> dict:
        """Convert body attributes to French format with renamed keys."""
        if not attributes or not attributes.get("success") or "content" not in attributes:
            return attributes
        content = attributes["content"].copy()
        if content.get("detection_type") != "body" or "attributes" not in content:
            return attributes
        attr = content["attributes"]
        key_map = {
            "couleur_haut": "couleur_vêtement_du_haut",
            "type_haut": "type_vêtement_du_haut",
            "couleur_bas": "couleur_vêtement_du_bas",
            "type_bas": "type_vêtement_du_bas",
            "sac": "porte_sac",
            "parapluie": "porte_parapluie"
        }
        new_attr = {}
        for k, v in attr.items():
            if k in ["sac", "parapluie"]:
                new_attr[key_map[k]] = False if str(v).strip().lower() in ["non", "no"] else True
            elif k in key_map:
                new_attr[key_map[k]] = v
            else:
                new_attr[k] = v
        return {
            "success": True,
            "content": {
                "detection_type": "corps",
                "attributes": new_attr
            }
        }

    def get_description_text(self, attributes: Dict, detection_type: str) -> str:
        """Convert attributes dictionary to a natural language description."""
        if not attributes:
            return "No attributes available."

        description_parts = []

        if detection_type == "car":
            description_parts.append("Véhicule détecté :")
            if attributes.get("type"):
                description_parts.append(f"Type : {attributes['type']}")
            if attributes.get("marque"):
                description_parts.append(f"Marque : {attributes['marque']}")
            if attributes.get("couleur"):
                description_parts.append(f"Couleur : {attributes['couleur']}")

        elif detection_type == "body":
            description_parts.append("Personne détectée :")
            if attributes.get("couleur_vêtement_du_haut"):
                description_parts.append(f"Haut : {attributes['couleur_vêtement_du_haut']} — {attributes.get('type_vêtement_du_haut', '')}")
            if attributes.get("couleur_vêtement_du_bas"):
                description_parts.append(f"Bas : {attributes['couleur_vêtement_du_bas']} — {attributes.get('type_vêtement_du_bas', '')}")
            if attributes.get("porte_sac"):
                description_parts.append(f"Sac : {'oui' if attributes['porte_sac'] else 'non'}")
            if attributes.get("porte_parapluie"):
                description_parts.append(f"Parapluie : {'oui' if attributes['porte_parapluie'] else 'non'}")

        elif detection_type == "face":
            description_parts.append("Visage détecté :")
            if attributes.get("sexe"):
                description_parts.append(f"Genre : {attributes['sexe']}")
            if attributes.get("age"):
                description_parts.append(f"Âge : {attributes['age']}")
            if attributes.get("teint_de_peau"):
                description_parts.append(f"Teint : {attributes['teint_de_peau']}")
            if attributes.get("coiffure"):
                description_parts.append(f"Coiffure : {attributes['coiffure']}")
            if attributes.get("barbe"):
                description_parts.append(f"Barbe : {'oui' if attributes['barbe'] else 'non'}")
            if attributes.get("moustache"):
                description_parts.append(f"Moustache : {'oui' if attributes['moustache'] else 'non'}")
            if attributes.get("chapeau"):
                description_parts.append(f"Chapeau : {'oui' if attributes['chapeau'] else 'non'}")
            if attributes.get("capuche"):
                description_parts.append(f"Capuche : {'oui' if attributes['capuche'] else 'non'}")
            if attributes.get("masque"):
                description_parts.append(f"Masque : {'oui' if attributes['masque'] else 'non'}")
            if attributes.get("lunettes"):
                description_parts.append(f"Lunettes : {'oui' if attributes['lunettes'] else 'non'}")

        result = ". ".join(description_parts) if description_parts else "No description available."
        logger.debug("📋 Generated description: %s", result)
        return result



    def get_description_with_vlm(
        self,
        attributes: Dict,
        detection_type: str,
        language: str = "fr"
    ) -> str:
        """
        Use the VLM to generate a natural-language description from attributes.

        Args:
            attributes: Attributes dictionary from VLM
            detection_type: Type of detection ("car", "body", "face")
            language: Language for the output (default: "fr")

        Returns:
            A natural language description string produced by the VLM.
        """
        if not attributes:
            return "No attributes available."

        # Prepare a compact attributes JSON for the prompt
        try:
            attributes_json = json.dumps(attributes, ensure_ascii=False, indent=2)
        except Exception:
            attributes_json = str(attributes)

        # Build prompt (French by default to match the project style)
        if language and language.lower().startswith("fr"):
            prompt = (
                "Tu es un assistant qui transforme des attributs visuels en une description détaillée en langage naturel.\n"
                "Voici les attributs extraits d'une image :\n"
                f"{attributes_json}\n\n"
                "Type de détection : {detection_type}\n\n"
                "Génère une description précise et naturelle en français de ce qui a été détecté.\n"
                "Si c'est un véhicule, décris le type, la marque et la couleur de manière fluide.\n"
                "Si c'est une personne, décris l'apparence physique, les vêtements et les accessoires de manière naturelle.\n"
                "Si c'est un visage, décris les traits faciaux et les caractéristiques de manière détaillée.\n"
                "Retourne uniquement le texte de la description, en une ou deux phrases claires et naturelles, sans métadiscours ni JSON."
            )
        else:
            prompt = (
                "You are an assistant that converts visual attributes into a detailed natural language description.\n"
                f"Here are the extracted attributes:\n{attributes_json}\n\n"
                f"Detection type: {detection_type}\n\n"
                "Generate a precise, natural description of what was detected.\n"
                "If it's a vehicle, describe the type, make and color fluently.\n"
                "If it's a person, describe physical appearance, clothing and accessories naturally.\n"
                "If it's a face, describe facial features and characteristics in detail.\n"
                "Return only the description text (one or two clear, natural sentences), no JSON or commentary."
            )

        payload = {
            "model": "Qwen/Qwen3-VL-2B-Instruct",
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": prompt
                        }
                    ]
                }
            ],
            "max_tokens": 150,  # Description plus courte que l'extraction d'attributs
            "temperature": 0.7  # Un peu plus de créativité pour la description
        }

        headers = {
            "Content-Type": "application/json"
        }

        # Ajouter l'authentification seulement si nécessaire
        if not self.skip_auth and self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        logger.debug("📤 Sending description request to VLM")

        try:
            response = requests.post(
                self.url,
                json=payload,
                headers=headers,
                timeout=30  # Timeout plus court pour la description
            )

            logger.info("📥 Description response status: %d", response.status_code)

            response.raise_for_status()
            resp_json = response.json()

            if "choices" not in resp_json or len(resp_json["choices"]) == 0:
                logger.error("❌ Unexpected description response format: %s", resp_json)
                return self.get_description_text(attributes, detection_type)

            raw_description = resp_json["choices"][0].get("message", {}).get("content", "")
            logger.debug("📝 Raw description: %s", raw_description)

            # Nettoyer la description
            cleaned_description = raw_description.strip()

            # Retirer les guillemets s'ils sont présents
            if cleaned_description.startswith('"') and cleaned_description.endswith('"'):
                cleaned_description = cleaned_description[1:-1]

            logger.info("✅ VLM description generated successfully")
            return cleaned_description

        except requests.exceptions.Timeout:
            logger.error("⏱️ Description request timed out, using rule-based fallback")
            return self.get_description_text(attributes, detection_type)
        except requests.exceptions.HTTPError as e:
            logger.error("❌ Description HTTP error: %s", e)
            return self.get_description_text(attributes, detection_type)
        except requests.exceptions.RequestException as e:
            logger.error("❌ Description request error: %s", e)
            return self.get_description_text(attributes, detection_type)

    def get_description_with_llm(
        self,
        attributes: Dict,
        detection_type: str,
        llm_model: Optional[str] = None,
        language: str = "fr"
    ) -> str:
        """
        Use an LLM to generate a detailed natural-language description from attributes.

        Args:
            attributes: Attributes dictionary from VLM
            detection_type: Type of detection ("car", "body", "face")
            llm_model: Optional LLM model name to use (overrides any global setting)
            language: Language for the output (default: "fr")

        Returns:
            A detailed description string produced by the LLM, or a fallback text if LLM is unavailable.
        """
        if not attributes:
            return "No attributes available."

        # Prepare a compact attributes JSON for the prompt
        try:
            attributes_json = json.dumps(attributes, ensure_ascii=False, indent=2)
        except Exception:
            attributes_json = str(attributes)

        # Build prompt (French by default to match the project style)
        if language and language.lower().startswith("fr"):
            prompt = (
                "Tu es un assistant qui transforme des attributs visuels en une description détaillée.\n"
                "Voici les attributs extraits :\n"
                f"{attributes_json}\n\n"
                "Utilise ces attributs pour rédiger une description précise et concise de la voiture/le visage/le corps.\n"
                "Si le detection_type est 'car', donne une description de voiture. Si c'est 'body',  donne une description de la personne. Si c'est 'face',  donne une description du visage.\n"
                "Si le detection_type est face, inclue des détails comme le genre, l'âge, le teint de peau, la coiffure, la présence de barbe, moustache, chapeau, capuche, masque, et lunettes.\n"
                "Si le detection_type est body, inclue des détails comme la couleur et le type de vêtement du haut et du bas, ainsi que la présence d'un sac ou d'un parapluie.\n "
                "Si le detection_type est car, inclue des détails comme le type de véhicule, la marque, et la couleur.\n"
                "Retourne uniquement le texte de la description, en une ou deux phrases claires, sans métadiscours ni JSON."
            )
        else:
            prompt = (
                "You are an assistant that converts visual attributes into a detailed description.\n"
                "Here are the extracted attributes:\n"
                f"{attributes_json}\n\n"
                "Use these attributes to write a precise, concise description of the scene/object/person.\n"
                "Return only the description text (one or two clear sentences), no JSON or commentary."
            )

        # Try to call the LLM via llama_index OpenAI wrapper if available
        try:
            # Import locally to avoid dependency at module import time
            from llama_index.llms.openai import OpenAI
            from llama_index.core import Settings

            # Configure LLM if a specific model is requested
            if llm_model:
                Settings.llm = OpenAI(model=llm_model)
            else:
                # If Settings.llm is not set, create a default OpenAI instance
                try:
                    _ = Settings.llm
                except Exception:
                    Settings.llm = OpenAI()

            resp = Settings.llm.complete(prompt)
            text = resp.text if hasattr(resp, "text") else str(resp)
            return text.strip()

        except Exception as e:
            # Fallback to the rule-based converter if LLM isn't available
            print(f"LLM description generation failed or unavailable: {e}. Using fallback formatter.")
            return self.get_description_text(attributes, detection_type)