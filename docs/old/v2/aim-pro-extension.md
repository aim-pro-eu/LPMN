# Learning Process Modeling Notation AIM-PRO extension — Specification (draft)

A proposed extension of the Learning Process Modeling Notation (LPMN) which integrates the AIM-PRO (AI Literacy for Multidisciplinary Professional Readiness and Outreach) framework elements for training and assessment. This extension introduces new elements, attributes, and constraints to the LPMN specification to support the modeling of AI literacy learning processes, without altering the core structure of LPMN. The extension is designed to be compatible with existing LPMN models, allowing for seamless integration of AI literacy concepts into learning process models.

**Status:** working draft, Dec 2026.

---

## Contents

---

## 1. Overview and Motivation

The AIM-PRO extension aims to enhance the LPMN framework by incorporating AI literacy concepts, enabling educators and instructional designers to model learning processes that include AI-related competencies, learning goals, and assessment strategies based on AIM-PRO foundational framework. This extension provides a structured approach to integrating AI literacy into Higher Education (HE), Small and Medium-sized Enterprises (SMEs), and Vocational Education and Training (VET) contexts, supporting the development of AI literacy skills among learners and trainers.

### 1.1 AIM-PRO Framework

Currently (December 2026), the AIM-PRO frameworks comprise the following elements:

| **AIM-PRO Element** | **Description** | **Task/Work Package** |
| --- | --- | --- |
| **Competences** | The specific AI literacy skills, knowledge, attitudes that learners are expected to acquire. The AIM-PRO catalog includes 104 competences. | T2.3 |
| **Pedagogical Strategies** | The teaching and learning approaches that can be employed to facilitate the acquisition of AI literacy competences. The AIM-PRO follows the **iSQD** pedagogical framework developed by VUB. | T5.1 |
| **OERs** | Open Educational Resources reviewed and curated by AIM-PRO Consortium for AI Literacy education. | WP3 |
| **Certification** | The assessment and certification methods that can be used to evaluate learners' acquisition of AI literacy competences. | T5.2 |
| **Sustainability** | The strategies, constraints and monitoring methods for ensuring sustainable use of AI in educational contexts. | WP4 |

## 2. AIM-PRO Extension Elements

### 2.1 AIM-PRO to LPMN Mapping

| **AIM-PRO Element** | **LPMN Element** | **Extension Strategy** |
| --- | --- | --- |
| **Competences** | `Competence` | New class extends LPMN `Competence`. |
| **Pedagogical Strategies** | `PedagogicalStrategy` | New class extends LPMN `PedagogicalStrategy`. |
| **OERs** | `EducationalResource` | New class extends LPMN `EducationalResource`. |
| **Sustainability Constraints** | `StructuralConstraint` | New classes extends LPMN `StructuralConstraint`. |
| **Competency Clusters** | | |
| **Certificate Learning Goals** | | |
| **Learning Scenarios** | | |
