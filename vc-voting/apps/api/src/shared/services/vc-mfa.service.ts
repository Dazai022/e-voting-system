/**
 * vc-mfa.service.ts
 *
 * NestJS service that validates VC-MFA tokens by calling the Python
 * Flask auth service. The Python service issues tokens after a voter
 * successfully completes visual cryptography authentication.
 *
 * Place this file at:
 *   apps/api/src/shared/services/vc-mfa.service.ts
 */
import { Injectable, Logger } from '@nestjs/common';
import { HttpService } from '@nestjs/axios';
import { firstValueFrom } from 'rxjs';
import { ConfigService } from '@nestjs/config';

export interface VcTokenValidationResult {
  valid: boolean;
  username?: string;
  ethAddress?: string;
  message?: string;
}

@Injectable()
export class VcMfaService {
  private readonly logger = new Logger(VcMfaService.name);
  private readonly vcMfaBaseUrl: string;

  constructor(
    private readonly httpService: HttpService,
    private readonly configService: ConfigService,
  ) {
    this.vcMfaBaseUrl = this.configService.get<string>(
      'VC_MFA_SERVICE_URL',
      'http://localhost:5000',
    );
  }

  /**
   * Validate a VC-MFA auth token with the Python auth service.
   * The Python service marks the token as used (one-time use).
   */
  async validateToken(token: string): Promise<VcTokenValidationResult> {
    try {
      const response = await firstValueFrom(
        this.httpService.post(`${this.vcMfaBaseUrl}/api/validate-token`, {
          token,
        }),
      );

      return {
        valid: response.data.valid === true,
        username: response.data.username,
        ethAddress: response.data.eth_address,
        message: response.data.message,
      };
    } catch (error) {
      this.logger.error(`VC-MFA token validation failed: ${error.message}`);
      return {
        valid: false,
        message: 'Could not reach VC-MFA authentication service.',
      };
    }
  }
}
