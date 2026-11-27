import React, { useState } from 'react';
import './TermsModal.css';

export default function TermsModal({ isOpen, onClose, onAccept }) {
  const [hasScrolledToBottom, setHasScrolledToBottom] = useState(false);

  if (!isOpen) return null;

  const handleScroll = (e) => {
    const { scrollTop, scrollHeight, clientHeight } = e.target;
    // When user reaches near bottom (within 40px), enable the accept button
    if (scrollTop + clientHeight >= scrollHeight - 40) {
      setHasScrolledToBottom(true);
    }
  };

  const handleAcceptClick = () => {
    if (!hasScrolledToBottom) return;
    if (onAccept) {
      onAccept();
    }
    onClose();
  };

  return (
    <div className="terms-modal-overlay" onClick={onClose}>
      <div 
        className="terms-modal-container" 
        onClick={(e) => e.stopPropagation()}
        role="dialog"
        aria-modal="true"
        aria-labelledby="terms-modal-title"
      >
        {/* Header */}
        <div className="terms-modal-header">
          <div className="terms-header-titles">
            <span className="terms-badge">Legal Agreement</span>
            <h2 id="terms-modal-title">User Terms and Conditions</h2>
            <p className="terms-subtitle">Version 4.6 • Effective July 22nd 2026</p>
          </div>
          <button 
            type="button" 
            className="terms-close-btn" 
            onClick={onClose}
            aria-label="Close"
          >
            ✕
          </button>
        </div>

        {/* Scrollable Body */}
        <div className="terms-modal-body" onScroll={handleScroll}>
          <div className="terms-callout-box">
            <strong>Mandatory Review:</strong> You must scroll through and review the agreement before you can accept the terms and proceed with registration.
            <div className="terms-download-row">
              <span>Official document reference: </span>
              <a 
                href="https://worldcoin.pactsafe.io/versions/6a6102141a49c00b6c5ef419.pdf" 
                target="_blank" 
                rel="noopener noreferrer"
                className="terms-download-link"
              >
                📄 Download Official PDF
              </a>
            </div>
          </div>

          <section className="terms-section">
            <h3>Tools for Humanity User Terms and Conditions</h3>
            <p>
              These Terms govern your use of World ID App, World App, and the websites, applications, and other services made available to you under these Terms (collectively, the “Services”). These Terms form an agreement between you and the applicable Tools for Humanity entity identified below: Tools For Humanity Corporation, if you reside outside the European Union, an EFTA State, or the United Kingdom; or Tools for Humanity GmbH, if you reside in the European Union, an EFTA State, or the United Kingdom. The applicable entity is referred to in these Terms as “Tools for Humanity,” “we,” “us,” or “our.” By using the Services, you agree to these Terms and the <a href="https://www.toolsforhumanity.com/legal/" target="_blank" rel="noopener noreferrer">Policies</a> incorporated into them, including our <a href="https://www.toolsforhumanity.com/legal/privacy-notice" target="_blank" rel="noopener noreferrer">Privacy Policy</a> (collectively, the “Terms”).
            </p>
          </section>

          <section className="terms-section">
            <h3>Eligibility Requirements</h3>
            <p>
              To use our Services, you must be:
            </p>
            <ul>
              <li><strong>Age of Majority:</strong> At least the age of majority in your country (and a minimum of 18 years old).</li>
              <li><strong>Jurisdiction:</strong> Not located in or a resident of: Cuba, Iran, Syria, North Korea, Russia, Venezuela, or the Crimea, Donetsk, Kherson, Zaporizhzhia, or Luhansk regions of Ukraine.</li>
              <li><strong>Sanctions Compliance:</strong> Not on any list of prohibited or restricted persons, such as those maintained by <a href="https://ofac.treasury.gov/" target="_blank" rel="noopener noreferrer">OFAC</a> or <a href="https://www.bis.doc.gov/" target="_blank" rel="noopener noreferrer">BIS</a>.</li>
            </ul>
            <p>
              By your use of the Services, you agree and represent that you fulfill these conditions.
            </p>
          </section>

          <section className="terms-section">
            <h3>Dispute Resolution &amp; Liability</h3>
            <p>
              Please make sure to read the Applicable Law and Limitation of Liability sections below, which explain how any disputes will be resolved and the extent of our liability to you; for some users this includes an <a href="https://www.toolsforhumanity.com/legal/arbitration-agreement" target="_blank" rel="noopener noreferrer">Arbitration Agreement</a> with an opt-out provision.
            </p>
          </section>

          <section className="terms-section">
            <h3>Privacy and Data Usage</h3>
            <p>
              We collect personal data to provide you with our Services. Review our <a href="https://www.toolsforhumanity.com/legal/privacy-notice" target="_blank" rel="noopener noreferrer">Privacy Policy</a> for details on data collection and usage. If you’re a non-EEA resident, you consent to how We handle data.
            </p>
          </section>

          <section className="terms-section">
            <h3>Prohibited Uses</h3>
            <p>
              Subject to our Terms, We grant you a limited license to access and use our Services. We may cancel or suspend this at any time, for any reason. You may not use our Services for:
            </p>
            <ul>
              <li>Illegal activity, such as fraud, predatory or deceptive practices, or money laundering;</li>
              <li>Excessive use, hacking, circumventing (e.g., via VPN), or interfering with our Services;</li>
              <li>Intellectual property infringement;</li>
              <li>Harassment, threats, abuse, harm, or impersonation of others; and/or</li>
              <li>Any other use that would harm the Services or interfere with others’ enjoyment of them.</li>
            </ul>
          </section>

          <section className="terms-section">
            <h3>Overview of Services</h3>
            <p>World ID App and World App (“the Apps”) offer some or all of the following features, the availability of which varies by country:</p>
            <ul>
              <li><strong><a href="https://world.org/world-id" target="_blank" rel="noopener noreferrer">World ID:</a></strong> World ID App and World App may provide interfaces for you to securely create, store, verify, and use your World ID to prove that you are a real and unique human without revealing who you are. The <a href="https://foundation.world.org/" target="_blank" rel="noopener noreferrer">World Foundation</a> stewards the World ID Protocol and its separate <a href="https://world.org/legal/user-terms-and-conditions" target="_blank" rel="noopener noreferrer">User Terms</a> govern your access to World ID and other related services.</li>
              <li><strong><a href="https://support.world.org/hc/en-us/articles/34407552401299-How-do-I-create-a-username" target="_blank" rel="noopener noreferrer">Usernames:</a></strong> Your World ID App and World App usernames must comply with the <a href="https://world.org/username-policy" target="_blank" rel="noopener noreferrer">Username Policy</a>.</li>
              <li><strong><a href="https://world.org/blog/announcements/introducing-face-auth-worldcoin-newest-private-security-enhancing-tech" target="_blank" rel="noopener noreferrer">Face Auth:</a></strong> Face Auth helps keep your World ID safe by making sure the person using a World ID is the same person who verified it at the Orb. If you delete your data, you may lose access to features that require Face Auth until you re-verify.</li>
              <li><strong><a href="https://world.org/blog/announcements/introducing-world-id-3-new-credentials-more-privacy-deep-fake-prevention" target="_blank" rel="noopener noreferrer">World ID Credentials:</a></strong> World ID Credentials enable you to securely store information from your identity documents on your phone. By using World ID Credentials, you represent that any documents you submit accurately and truthfully represent you, and acknowledge submitting false information may be a criminal offense under applicable law.</li>
              <li><strong><a href="https://world.org/integrations/selfie-check" target="_blank" rel="noopener noreferrer">Selfie Check:</a></strong> You can choose to use a selfie photograph as an additional check on your World ID (Selfie Check). The photograph is stored locally on your device. The selfie is processed primarily to confirm that a live person is present (liveness), and as a medium-assurance signal to help detect duplicate or automated accounts. Only anonymized data is retained by Us.</li>
              <li><strong><a href="https://support.world.org/hc/en-us/articles/31458534130579-How-do-I-use-and-manage-Mini-Apps-in-World-App" target="_blank" rel="noopener noreferrer">Mini Apps:</a></strong> World ID App and World App enable you to access additional mini applications (“Mini Apps”) via the Mini Apps store. We provide a small number of our own Mini Apps (generally labeled “Built by Tools for Humanity” in the <a href="https://world.org/ecosystem" target="_blank" rel="noopener noreferrer">World Ecosystem</a> and our Mini Apps store), but most Mini Apps are provided by third-party developers. Third-party Mini Apps may be subject to their own terms.</li>
              <li><strong><a href="https://world.org/blog/announcements/introducing-world-app-3-super-app-humans" target="_blank" rel="noopener noreferrer">Wallet:</a></strong> World App includes a self-custodial wallet (“Wallet”) for storing cryptocurrencies and other digital assets (collectively “Digital Tokens”). YOU ARE RESPONSIBLE FOR YOUR PRIVATE KEY. IF YOU LOSE IT, YOU WILL PERMANENTLY LOSE ACCESS TO YOUR WALLET AND DIGITAL TOKENS. We strongly recommend that you backup your private key.</li>
              <li><strong><a href="https://support.world.org/hc/en-us/articles/34890137136147-I-m-having-issues-with-transferring-to-centralized-exchanges-and-withdrawing-from-my-Vault" target="_blank" rel="noopener noreferrer">Third-Party Exchanges:</a></strong> World App offers an interface for users to buy, sell, and swap Digital Tokens via third-party exchanges. At no time are your Digital Tokens transferred to us.</li>
              <li><strong><a href="https://support.world.org/hc/en-us/articles/32349648636691-What-is-a-Dollar-Vault" target="_blank" rel="noopener noreferrer">USDC Vault:</a></strong> USDC Vault provides an interface for users to swap certain Digital Tokens using a non-custodial, permissionless, decentralized smart contract.</li>
            </ul>
          </section>

          <section className="terms-section">
            <h3>Promotions</h3>
            <p>
              We may offer various claims, incentives, or referral rewards to users; for details check the Apps. We may modify or cancel these offers at any time.
            </p>
          </section>

          <section className="terms-section">
            <h3>Intellectual Property</h3>
            <p>
              You retain ownership of any content you post on our Services, but you provide Us with a worldwide, non-exclusive, royalty-free license to use, reproduce, distribute, prepare derivative works from, modify, display, and perform all or any portion to the extent necessary to provide our Services.
            </p>
            <p>
              If you believe that your content has been exploited in a way that constitutes copyright infringement, you may notify our designated agent at: <a href="mailto:legalnotice@toolsforhumanity.com">legalnotice@toolsforhumanity.com</a>.
            </p>
            <p>
              We retain all rights in the proprietary information and material included in the Apps and Services, including but not limited to content, graphics, user interface, audio clips, video clips, editorial content, and the scripts and software used to implement the Apps and Services.
            </p>
          </section>

          <section className="terms-section">
            <h3>Fees and Taxes</h3>
            <p>
              <strong>Transaction Fees:</strong> By using the Services, you agree to pay all applicable fees, including transaction fees for Digital Token swaps and transactions. We will let you know of any applicable fee before you make a transaction. Bank fees, credit card and debit card fees charged for any Digital Token purchases may be netted out of the settled amount of your Digital Token purchases.
            </p>
            <p>
              <strong>Network Fees:</strong> Interactions with blockchains may also incur a network or “gas” fee. The network fee is charged by and paid to the blockchain network, not to us, for facilitating any interactions. You are solely responsible for any applicable taxes related to your transactions.
            </p>
          </section>

          <section className="terms-section">
            <h3>Applicable Law</h3>
            <p>
              <strong>IF YOU LIVE IN THE UNITED STATES OR CANADA:</strong> YOU AGREE THAT ANY DISPUTES WILL BE RESOLVED BY BINDING AND FINAL ARBITRATION, AND WAIVE YOUR RIGHT TO A TRIAL BY JURY OR TO PARTICIPATE AS A PLAINTIFF OR CLASS. BY ACCEPTING THESE TERMS, YOU EXPRESSLY CONSENT TO ARBITRATION. (Read our <a href="https://www.toolsforhumanity.com/legal/arbitration-agreement" target="_blank" rel="noopener noreferrer">Arbitration Agreement</a>, incorporated by reference, for more details, including how to opt-out of this.)
            </p>
            <p>
              If you live in the European Union, an EFTA state, or the United Kingdom, German law governs these Terms, and any disputes must be resolved in the District Court of Munich, Germany (LG München I).
            </p>
            <p>
              If you live elsewhere, California law applies, and disputes must be handled in the U.S. District Court for the Northern District of California or state courts in San Francisco County, California.
            </p>
            <p>
              If local laws don’t allow this, the laws of your country of residence apply instead.
            </p>
          </section>

          <section className="terms-section">
            <h3>Limitation of Liability</h3>
            <p>
              Your use of our Services is at your own risk. Our services are provided on an “AS-IS” and “AS AVAILABLE” basis without any representation or warranty, whether express, implied, or statutory. To the maximum extent permitted by law, We specifically disclaim any warranties of title, merchantability, fitness for a particular purpose, or non-infringement.
            </p>
            <p>
              <strong>IF YOU ARE A CALIFORNIA RESIDENT:</strong> you waive the benefits and protections of California Civil Code § 1542, which provides: “[a] general release does not extend to claims that the creditor or releasing party does not know or suspect to exist in his or her favor at the time of executing the release and that, if known by him or her, would have materially affected his or her settlement with the debtor or released party.”
            </p>
            <p>
              To the maximum extent permitted by law, We are not liable for any indirect, incidental, consequential, special, or punitive damages arising out of or related to your use of the Services, and under no circumstances will We be liable to you for any direct claims, proceedings, liabilities, obligations, damages, losses, or costs in an amount exceeding the greater of $100.00 or the fees you paid Us in the 12 months preceding the claim.
            </p>
          </section>

          <section className="terms-section">
            <h3>Miscellaneous</h3>
            <p>
              We may update our Terms from time to time. If a change materially affects your rights, or where otherwise required by applicable law, we’ll give you reasonable advance notice before it takes effect. If you don’t agree to the updated Terms, you should stop using our Services; your continued use after the effective date means you accept them, except where applicable law requires your express consent.
            </p>
            <p>
              If any part of these Terms is unenforceable, the rest will still remain in effect. Provisions that by their nature should survive termination will survive any expiration or termination of these Terms.
            </p>
            <p>
              You may send legal notices to Us at <a href="mailto:legalnotice@toolsforhumanity.com">legalnotice@toolsforhumanity.com</a>.
            </p>
            <p style={{ marginTop: '1rem', fontSize: '0.8rem', color: '#64748b' }}>
              Reference Token: TFHUSERTOS20260710
            </p>
          </section>
        </div>

        {/* Footer */}
        <div className="terms-modal-footer">
          <div className="terms-footer-tip">
            {!hasScrolledToBottom ? (
              <span style={{ color: '#d97706', fontWeight: 600 }}>
                📜 Please scroll to the bottom to unlock the Accept button
              </span>
            ) : (
              <span style={{ color: '#16a34a', fontWeight: 600 }}>
                ✅ You have reviewed the terms. Click Accept to confirm.
              </span>
            )}
          </div>
          <div className="terms-footer-actions">
            <button 
              type="button" 
              className="terms-btn-secondary" 
              onClick={onClose}
            >
              Cancel
            </button>
            <button 
              type="button" 
              className={`terms-btn-primary ${!hasScrolledToBottom ? 'disabled-scroll-lock' : ''}`}
              onClick={handleAcceptClick}
              disabled={!hasScrolledToBottom}
              title={!hasScrolledToBottom ? "Please scroll through all terms before accepting" : "Accept Terms"}
            >
              {hasScrolledToBottom ? "I Have Reviewed & Accept Terms" : "Scroll Down to Accept"}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
